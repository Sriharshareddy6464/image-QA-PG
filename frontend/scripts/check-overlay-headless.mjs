import { createHash } from "node:crypto";
import { readFile, mkdir, writeFile } from "node:fs/promises";
import { basename, join } from "node:path";

const options = Object.fromEntries(process.argv.slice(2).reduce((pairs, arg, index, args) => {
  if (!arg.startsWith("--")) return pairs;
  pairs.push([arg.slice(2), args[index + 1]]);
  return pairs;
}, []));
const apiBase = options.api ?? "http://127.0.0.1:8010";
const frontendUrl = options.frontend ?? "http://127.0.0.1:5174";
const cdpBase = options.cdp ?? "http://127.0.0.1:9223";
const shotsDir = options.shots ?? join(process.env.TEMP ?? process.env.TMP ?? ".", "imgqa-cv2-shots");
const fixtureDir = options.fixtures ?? join(process.env.TEMP ?? process.env.TMP ?? ".", "imgqa-cv2-fixtures");
await mkdir(shotsDir, { recursive: true });

const cases = [
  { name: "portrait", path: join(process.cwd(), "../backend/scripts/fixtures/classification/photo_person_portrait.jpg") },
  { name: "landscape", path: join(process.cwd(), "../backend/scripts/fixtures/detection/prod_multi_person_group.jpg") },
  { name: "exif-rotated", path: join(fixtureDir, "exif_rotated.jpg") },
  { name: "large-3000x2000", path: join(fixtureDir, "large_3000x2000.jpg") },
];

function sha256(bytes) {
  return createHash("sha256").update(bytes).digest("hex");
}

async function api(path, init = {}) {
  const response = await fetch(`${apiBase}${path}`, init);
  const data = response.status === 204 ? null : await response.json().catch(() => null);
  if (!response.ok) throw new Error(`${init.method ?? "GET"} ${path}: ${response.status} ${JSON.stringify(data)}`);
  return data;
}

async function uploadImage(path, filename, roleOrCategory) {
  const bytes = await readFile(path);
  const form = new FormData();
  if (roleOrCategory.scope === "query") {
    form.set("role", "generated");
  } else {
    form.set("category", "mastershot_images");
    form.set("kind", "mastershot_image");
    form.set("active", "true");
  }
  form.set("file", new Blob([bytes], { type: "image/jpeg" }), filename);
  const endpoint = roleOrCategory.scope === "query"
    ? `/api/sessions/${roleOrCategory.parentId}/images`
    : `/api/batches/${roleOrCategory.parentId}/assets`;
  const asset = await api(endpoint, { method: "POST", body: form });
  return { asset, hash: sha256(bytes), bytes };
}

async function waitForEvidence(scope, parentId, assetId) {
  const path = scope === "query"
    ? `/api/sessions/${parentId}/images/${assetId}/detections`
    : `/api/batches/${parentId}/assets/${assetId}/detections`;
  const deadline = Date.now() + 120_000;
  let last = "not available yet";
  while (Date.now() < deadline) {
    try {
      const evidence = await api(path);
      if (evidence.run?.status) {
        if (["ok", "unavailable", "failed", "disabled", "skipped"].includes(evidence.run.status)) return evidence;
        last = evidence.run.status;
      }
    } catch (error) {
      last = error.message;
    }
    await new Promise((resolve) => setTimeout(resolve, 700));
  }
  throw new Error(`Timed out waiting for ${scope} detection on ${assetId}: ${last}`);
}

const created = { sessions: [], batches: [] };
for (const scope of ["query", "batch"]) {
  const createdParent = scope === "query"
    ? await api("/api/sessions", { method: "POST" })
    : await api("/api/batches", { method: "POST" });
  const parentId = scope === "query" ? createdParent.session_id : createdParent.batch_id;
  created[scope === "query" ? "sessions" : "batches"].push(parentId);
  const records = [];
  for (const item of cases) {
    const { asset, hash } = await uploadImage(item.path, `${item.name}.jpg`, { scope, parentId });
    const evidence = await waitForEvidence(scope, parentId, asset.id);
    if (evidence.run.status !== "ok") throw new Error(`${scope}/${item.name} detector status=${evidence.run.status}`);
    const response = await fetch(`${apiBase}${scope === "query" ? `/api/sessions/${parentId}/images/${asset.id}` : `/api/batches/${parentId}/assets/${asset.id}`}`);
    const servedHash = sha256(new Uint8Array(await response.arrayBuffer()));
    if (servedHash !== hash) throw new Error(`${scope}/${item.name} stored source hash differs from upload`);
    records.push({ ...item, assetId: asset.id, evidence, sourceHash: hash, servedHash });
  }

  const target = await (await fetch(`${cdpBase}/json/new?${encodeURIComponent(frontendUrl)}`, { method: "PUT" })).json();
  const socket = new WebSocket(target.webSocketDebuggerUrl);
  let sequence = 0;
  const pending = new Map();
  const consoleMessages = [];
  socket.addEventListener("message", (event) => {
    const message = JSON.parse(event.data);
    if (message.method === "Runtime.consoleAPICalled") {
      consoleMessages.push((message.params.args ?? []).map((item) => item.value ?? item.description ?? "").join(" "));
    }
    if (message.id && pending.has(message.id)) {
      const { resolve, reject } = pending.get(message.id);
      pending.delete(message.id);
      if (message.error) reject(new Error(message.error.message));
      else resolve(message.result);
    }
  });
  await new Promise((resolve, reject) => {
    socket.addEventListener("open", resolve, { once: true });
    socket.addEventListener("error", reject, { once: true });
  });
  const send = (method, params = {}) => new Promise((resolve, reject) => {
    const id = ++sequence;
    pending.set(id, { resolve, reject });
    socket.send(JSON.stringify({ id, method, params }));
  });
  const evaluate = async (expression) => {
    const response = await send("Runtime.evaluate", { expression, returnByValue: true, awaitPromise: true });
    if (response.exceptionDetails) throw new Error(response.exceptionDetails.text);
    return response.result.value;
  };
  const imageExpression = (assetId) => `(() => { const id = ${JSON.stringify(assetId)}; return [...document.images].find(el => el.src.includes(id) && el.parentElement?.querySelector(':scope > svg[aria-label="Object detection boxes"]')); })()`;
  await send("Page.enable");
  await send("Runtime.enable");
  await send("Emulation.setDeviceMetricsOverride", { width: 1600, height: 1100, deviceScaleFactor: 1, mobile: false });

  let rejectedShownInScope = 0;
  for (const record of records) {
    const route = scope === "query" ? `/studio/${created.sessions[0]}` : `/batches/${created.batches[0]}`;
    await send("Page.navigate", { url: `${frontendUrl}${route}` });
    let ready = false;
    for (let retry = 0; retry < 100; retry += 1) {
      try {
        ready = await evaluate(`(() => { const image = ${imageExpression(record.assetId)}; return !!image?.complete && image.naturalWidth > 0; })()`);
      } catch {
        ready = false;
      }
      if (ready) break;
      await new Promise((resolve) => setTimeout(resolve, 250));
    }
    if (!ready) throw new Error(`${scope}/${record.name} image/overlay did not render in app`);

    const setup = await evaluate(`(async () => {
      const image = ${imageExpression(record.assetId)};
      const host = image.parentElement;
      if (!host) return { error: 'overlay host missing' };
      host.scrollIntoView({ block: 'center' });
      const panel = host.parentElement?.parentElement;
      const rejectedToggle = [...(panel?.querySelectorAll('button') ?? [])].find(button => /^Show \\d+ rejected boxes$/.test(button.textContent.trim()));
      if (rejectedToggle) rejectedToggle.click();
      await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
      const rejected = [...host.querySelectorAll('svg g[data-decision="filtered"]')];
      const target = rejected[0] ?? host.querySelector('svg g[data-decision="accepted"]');
      if (target) target.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, view: window }));
      await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
      const listNesting = [...document.querySelectorAll('ul')].some(ul => ul.querySelector(':scope > button, :scope > li > button > li'));
      const groups = [...host.querySelectorAll('svg g[data-detection-id]')];
      let selected = groups.find(group => group.getAttribute('aria-pressed') === 'true');
      const inspect = [...(panel?.querySelectorAll('button') ?? [])].find(button => button.textContent.trim() === 'Inspect detections');
      if (inspect) {
        inspect.click();
        await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
        const row = [...document.querySelectorAll('li > button')].find(button => button.textContent.includes(selected?.dataset.detectionId ?? '\u0000'));
        if (row) {
          row.click();
          await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
          selected = [...host.querySelectorAll('svg g[data-detection-id]')].find(group => group.getAttribute('aria-pressed') === 'true');
        }
      }
      return { rejectedCount: rejected.length, targetId: target?.dataset.detectionId ?? null, groupCount: groups.length, selectedId: selected?.dataset.detectionId ?? null, selectedDecision: selected?.dataset.decision ?? null, rowSelectedSameId: selected?.dataset.detectionId === target?.dataset.detectionId, listNesting, hostWidth: host.clientWidth, imageNaturalWidth: image.naturalWidth, imageNaturalHeight: image.naturalHeight };
    })()`);
    if (setup.error) throw new Error(`${scope}/${record.name}: ${setup.error}`);
    if (!setup.selectedId) throw new Error(`${scope}/${record.name}: clicking box failed to select it (${JSON.stringify(setup)})`);
    if (!setup.rowSelectedSameId) throw new Error(`${scope}/${record.name}: selecting its list row did not keep the matching box selected`);
    rejectedShownInScope += setup.rejectedCount;
    if (setup.listNesting) throw new Error(`${scope}/${record.name}: invalid list/button nesting found`);

    const metrics = await evaluate(`(() => {
      const image = ${imageExpression(record.assetId)};
      const host = image.parentElement;
      const imageRect = image.getBoundingClientRect();
      const result = [];
      for (const group of host.querySelectorAll('svg g[data-detection-id]')) {
        const item = [...${JSON.stringify([...record.evidence.detections, ...record.evidence.filtered_detections])}].find(row => row.detection_id === group.dataset.detectionId);
        if (!item) continue;
        const rect = group.querySelector('rect');
        const box = rect.getBBox();
        const matrix = rect.getScreenCTM();
        const corner = (x,y) => new DOMPoint(x,y).matrixTransform(matrix);
        const a = corner(box.x, box.y); const b = corner(box.x + box.width, box.y + box.height);
        const source = item.bbox_source_pixels;
        const width = item.image_width; const height = item.image_height;
        const expected = [imageRect.left + source[0]/width*imageRect.width, imageRect.top + source[1]/height*imageRect.height, imageRect.left + source[2]/width*imageRect.width, imageRect.top + source[3]/height*imageRect.height];
        const actual = [a.x,a.y,b.x,b.y];
        result.push({ id: item.detection_id, source, sourceWidth: width, sourceHeight: height, actual, expected, error: Math.max(...actual.map((value,index) => Math.abs(value-expected[index]))) });
      }
      return { imageLeft: imageRect.left, imageTop: imageRect.top, imageWidth: imageRect.width, imageHeight: imageRect.height, svgRect: host.querySelector('svg').getBoundingClientRect().toJSON(), naturalWidth: image.naturalWidth, naturalHeight: image.naturalHeight, errors: result, maxError: Math.max(0, ...result.map(item => item.error)) };
    })()`);
    if (metrics.maxError > 2) throw new Error(`${scope}/${record.name} corner error ${metrics.maxError.toFixed(3)}px exceeds 2px (${JSON.stringify(metrics)})`);

    const screenshotPath = join(shotsDir, `${scope}-${record.name}.png`);
    const shot = await send("Page.captureScreenshot", { format: "png", captureBeyondViewport: false });
    await writeFile(screenshotPath, Buffer.from(shot.data, "base64"));
    const sourceHashAfter = sha256(await readFile(record.path));
    const assetPath = scope === "query"
      ? `/api/sessions/${created.sessions[0]}/images/${record.assetId}`
      : `/api/batches/${created.batches[0]}/assets/${record.assetId}`;
    const servedHashAfter = sha256(new Uint8Array(await (await fetch(`${apiBase}${assetPath}`)).arrayBuffer()));
    if (sourceHashAfter !== record.sourceHash || servedHashAfter !== record.servedHash) {
      throw new Error(`${scope}/${record.name}: image hash changed during screenshot proof (source ${record.sourceHash} -> ${sourceHashAfter}; served ${record.servedHash} -> ${servedHashAfter})`);
    }

    const hideSelectedCheck = await evaluate(`(async () => {
      const image = ${imageExpression(record.assetId)};
      const host = image.parentElement;
      const panel = host.parentElement?.parentElement;
      const toggle = [...(panel?.querySelectorAll('button') ?? [])].find(button => button.textContent.trim() === 'Hide rejected boxes');
      if (toggle) toggle.click();
      await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
      const selected = [...host.querySelectorAll('svg g[data-detection-id]')].find(group => group.getAttribute('aria-pressed') === 'true');
      return { selectedId: selected?.dataset.detectionId ?? null, selectedIsRejected: selected?.dataset.decision === 'filtered', rejectedVisible: host.querySelectorAll('svg g[data-decision="filtered"]').length };
    })()`);
    const selectedVisibilityOk = setup.selectedDecision === "filtered"
      ? hideSelectedCheck.selectedId === setup.selectedId && hideSelectedCheck.selectedIsRejected && hideSelectedCheck.rejectedVisible === 1
      : hideSelectedCheck.selectedId === setup.selectedId && !hideSelectedCheck.selectedIsRejected;
    if (!selectedVisibilityOk) {
      throw new Error(`${scope}/${record.name}: selection visibility after hiding rejected boxes is wrong: ${JSON.stringify(hideSelectedCheck)}`);
    }
    if (metrics.maxError > 2) throw new Error("screen corner error exceeds tolerance");
    const warnings = consoleMessages.filter(message => /validateDOMNesting|cannot appear as a descendant|react does not recognize/i.test(message));
    if (warnings.length) throw new Error(`${scope}/${record.name}: React warning(s): ${warnings.join(" | ")}`);
    process.stdout.write(`${JSON.stringify({ scope, name: record.name, screenshotPath, status: record.evidence.run.status, accepted: record.evidence.detections.length, rejected: record.evidence.filtered_detections.length, selected: setup.selectedId, image: metrics, sourceHashBefore: record.sourceHash, sourceHashAfter, servedHashBefore: record.servedHash, servedHashAfter, consoleWarnings: warnings.length })}\n`);
  }
  if (rejectedShownInScope === 0) throw new Error(`${scope}: no real rejected detections were available to verify`);
  socket.close();
}

for (const sessionId of created.sessions) await api(`/api/sessions/${sessionId}`, { method: "DELETE" });
for (const batchId of created.batches) await api(`/api/batches/${batchId}`, { method: "DELETE" });
