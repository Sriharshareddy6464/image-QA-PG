import http from "node:http";
import { randomUUID } from "node:crypto";
import { extname } from "node:path";

const args = process.argv.slice(2);
function getArg(flag, fallback) {
  const idx = args.indexOf(flag);
  if (idx === -1 || idx + 1 >= args.length) return fallback;
  return args[idx + 1];
}

const PORT = Number(getArg("--port", process.env.PORT ?? "8000"));
const HOST = getArg("--host", "127.0.0.1");
const DELAY_MS = Number(getArg("--delay-ms", "0"));
const STUB_LEGACY = args.includes("--stub-legacy");
const SEED_SAMPLE = args.includes("--seed");

const IMAGE_EXTS = new Set([".png", ".jpg", ".jpeg", ".webp"]);
const IMAGE_MIMES = new Set(["image/png", "image/jpeg", "image/jpg", "image/webp"]);
const SHEET_EXTS = new Set([".xlsx", ".csv", ".pdf", ".docx", ".md", ".txt"]);

const EXT_TO_MIME = {
  ".png": "image/png",
  ".jpg": "image/jpeg",
  ".jpeg": "image/jpeg",
  ".webp": "image/webp",
  ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
  ".csv": "text/csv; charset=utf-8",
  ".pdf": "application/pdf",
  ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
  ".md": "text/markdown; charset=utf-8",
  ".txt": "text/plain; charset=utf-8",
};

const sessions = new Map();
const fileBlobs = new Map(); // fileId -> { bytes: Buffer, mimeType: string, name: string }
const runsBySession = new Map(); // sessionId -> run
const runTimers = new Map(); // sessionId -> Timeout
const redoPromptsBySession = new Map(); // sessionId -> [prompt]
const redoCounterBySession = new Map(); // sessionId -> number

// Optional test-control hooks for deterministic failure / rejection / run testing.
let failNextUploads = 0;
let failUploadStatus = 500;
let failUploadDetail = "Simulated upload failure.";
let failNextListPaths = new Set();
let failListPaths = new Set();
let uploadRequestCounter = 0;
let rejectFileNames = new Set();
let runMode = "nulls"; // "nulls" | "verdicts" | "sorting"
let runStepMs = 200;
let failShotIndex = null; // 0-based shot index to mark failed
let failLatestRunHttpStatus = null; // e.g. 502 with empty body
let failNextResultPatches = 0;

function nowIso() {
  return new Date().toISOString();
}

function makeFileUrl(sessionId, fileId) {
  return `/api/query-sessions/${encodeURIComponent(sessionId)}/files/${encodeURIComponent(fileId)}`;
}

function serializeFile(file) {
  return file ? { ...file } : null;
}

function serializeSession(session) {
  return {
    id: session.id,
    title: session.title,
    created_at: session.created_at,
    updated_at: session.updated_at,
    master_shots: session.master_shots.map(serializeFile),
    shot_sheet: serializeFile(session.shot_sheet),
    shots: session.shots.map(serializeFile),
  };
}

function serializeSummary(session) {
  return {
    id: session.id,
    title: session.title,
    created_at: session.created_at,
    updated_at: session.updated_at,
    master_count: session.master_shots.length,
    shot_count: session.shots.length,
  };
}

function readPngDimensions(bytes) {
  if (!bytes || bytes.length < 24) return { width: null, height: null };
  if (bytes[0] === 0x89 && bytes[1] === 0x50 && bytes[2] === 0x4e && bytes[3] === 0x47) {
    return {
      width: bytes.readUInt32BE(16),
      height: bytes.readUInt32BE(20),
    };
  }
  return { width: null, height: null };
}

function clearRunTimer(sessionId) {
  const existing = runTimers.get(sessionId);
  if (existing) {
    clearTimeout(existing);
    runTimers.delete(sessionId);
  }
}

function buildResultForShot(session, shot, shotIdx) {
  const blob = fileBlobs.get(shot.id);
  const dims = readPngDimensions(blob?.bytes);

  if (failShotIndex !== null && shotIdx === failShotIndex) {
    return {
      file_id: shot.id,
      status: "failed",
      error: "Could not decode image file.",
      width: dims.width,
      height: dims.height,
      detections: [],
      master_id: null,
      sort_status: null,
      not_detected: null,
      verdict: null,
      reason: "",
    };
  }

  const detections = [
    {
      label: "subject",
      score: 0.94,
      box: [0.22, 0.18, 0.56, 0.52],
    },
    {
      label: "prop",
      score: 0.78,
      box: [0.64, 0.58, 0.24, 0.26],
    },
  ];

  if (runMode === "verdicts") {
    const cycle = ["correct", "wrong", "redo", null];
    const verdict = cycle[shotIdx % cycle.length];
    const master = session.master_shots.length > 0
      ? session.master_shots[shotIdx % session.master_shots.length]
      : null;
    const sortCycle = ["sorted", "sorted", "unsure", null];
    const sort_status = master ? sortCycle[shotIdx % sortCycle.length] : null;
    const not_detected =
      verdict === "wrong"
        ? ["hat", "jacket"]
        : verdict === "redo"
          ? ["lamp"]
          : verdict === "correct"
            ? []
            : null;
    const reason =
      verdict === "wrong"
        ? "Missing jacket and hat from master shot."
        : verdict === "redo"
          ? "Lighting differs from master."
          : verdict === "correct"
            ? "Matches master framing and elements."
            : "";

    return {
      file_id: shot.id,
      status: "done",
      error: "",
      width: dims.width,
      height: dims.height,
      detections,
      master_id: verdict === null ? null : master?.id ?? null,
      sort_status,
      not_detected,
      verdict,
      reason,
    };
  }

  if (runMode === "sorting") {
    const master = session.master_shots.length > 0 ? session.master_shots[0] : null;
    const states = [
      { sort_status: "sorted", master_id: master?.id ?? null },
      { sort_status: "unsure", master_id: master?.id ?? null },
      { sort_status: "no_match", master_id: null },
    ];
    const picked = states[shotIdx % states.length];
    return {
      file_id: shot.id,
      status: "done",
      error: "",
      width: dims.width,
      height: dims.height,
      detections,
      master_id: picked.master_id,
      sort_status: picked.sort_status,
      not_detected: null,
      verdict: null,
      reason: "",
    };
  }

  // Default "nulls" mode matching the current backend version
  return {
    file_id: shot.id,
    status: "done",
    error: "",
    width: dims.width,
    height: dims.height,
    detections,
    master_id: null,
    sort_status: null,
    not_detected: null,
    verdict: null,
    reason: "",
  };
}

function scheduleRunProgress(sessionId) {
  clearRunTimer(sessionId);

  const step = () => {
    const session = sessions.get(sessionId);
    const run = runsBySession.get(sessionId);
    if (!session || !run) return;

    if (run.status === "queued") {
      run.status = "running";
      runTimers.set(sessionId, setTimeout(step, runStepMs));
      return;
    }

    if (run.status === "running") {
      const nextIdx = run.results.findIndex((r) => r.status === "waiting");
      if (nextIdx === -1) {
        run.status = "done";
        run.finished_at = nowIso();
        runTimers.delete(sessionId);
        return;
      }

      const shot = session.shots[nextIdx];
      run.results[nextIdx] = buildResultForShot(session, shot, nextIdx);
      run.done = run.results.filter((r) => r.status === "done" || r.status === "failed").length;

      if (run.done >= run.total) {
        run.status = "done";
        run.finished_at = nowIso();
        runTimers.delete(sessionId);
        return;
      }

      runTimers.set(sessionId, setTimeout(step, runStepMs));
    }
  };

  runTimers.set(sessionId, setTimeout(step, Math.max(40, Math.floor(runStepMs / 2))));
}

function wait(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function sendJson(res, status, body) {
  const payload = Buffer.from(JSON.stringify(body), "utf8");
  res.writeHead(status, {
    "Content-Type": "application/json; charset=utf-8",
    "Content-Length": payload.length,
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Methods": "GET,POST,PUT,PATCH,DELETE,OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type",
  });
  res.end(payload);
}

function sendNoContent(res) {
  res.writeHead(204, {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Methods": "GET,POST,PUT,PATCH,DELETE,OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type",
  });
  res.end();
}

function sendError(res, status, detail) {
  sendJson(res, status, { detail });
}

async function readBody(req) {
  const chunks = [];
  for await (const chunk of req) {
    chunks.push(chunk);
  }
  return Buffer.concat(chunks);
}

async function readJsonBody(req) {
  const raw = await readBody(req);
  if (raw.length === 0) return {};
  return JSON.parse(raw.toString("utf8"));
}

async function readFormData(req) {
  const raw = await readBody(req);
  const contentType = req.headers["content-type"] || "";
  const response = new Response(raw, { headers: { "Content-Type": contentType } });
  return response.formData();
}

function validateImage(file) {
  const ext = extname(file.name || "").toLowerCase();
  const mime = (file.type || "").toLowerCase();
  if (rejectFileNames.has(file.name)) {
    return { valid: false, reason: "Rejected by server policy." };
  }
  if (!IMAGE_EXTS.has(ext) && !IMAGE_MIMES.has(mime)) {
    return { valid: false, reason: "Unsupported file type. Use PNG, JPG, or WebP images." };
  }
  if (ext && !IMAGE_EXTS.has(ext)) {
    return { valid: false, reason: "Unsupported file type. Use PNG, JPG, or WebP images." };
  }
  return { valid: true };
}

function validateSheet(file) {
  const ext = extname(file.name || "").toLowerCase();
  if (!SHEET_EXTS.has(ext)) {
    return { valid: false, reason: "Unsupported file type. Use xlsx, csv, pdf, docx, md, or txt." };
  }
  return { valid: true };
}

function inferMime(file) {
  if (file.type && file.type !== "application/octet-stream") return file.type;
  const ext = extname(file.name || "").toLowerCase();
  return EXT_TO_MIME[ext] || "application/octet-stream";
}

function makeSeedSessions() {
  const now = Date.now();
  const list = [
    {
      id: "q-seed-1",
      title: "Rooftop chase continuity",
      created_at: new Date(now - 180 * 60_000).toISOString(),
      updated_at: new Date(now - 25 * 60_000).toISOString(),
      master_shots: [],
      shot_sheet: null,
      shots: [],
    },
    {
      id: "q-seed-2",
      title: "Lobby dialogue reverse",
      created_at: new Date(now - 600 * 60_000).toISOString(),
      updated_at: new Date(now - 120 * 60_000).toISOString(),
      master_shots: [],
      shot_sheet: null,
      shots: [],
    },
  ];
  for (const s of list) sessions.set(s.id, s);
}

if (SEED_SAMPLE) makeSeedSessions();

const server = http.createServer(async (req, res) => {
  try {
    if (req.method === "OPTIONS") {
      sendNoContent(res);
      return;
    }

    const parsedUrl = new URL(req.url || "/", `http://${HOST}:${PORT}`);
    const pathname =
      parsedUrl.pathname.length > 1
        ? parsedUrl.pathname.replace(/\/+$/, "")
        : parsedUrl.pathname;

    if (DELAY_MS > 0 && pathname.startsWith("/api/")) {
      await wait(DELAY_MS);
    }

    // Test-control endpoints
    if (pathname === "/__mock/reset" && req.method === "POST") {
      for (const sessionId of runTimers.keys()) clearRunTimer(sessionId);
      sessions.clear();
      fileBlobs.clear();
      runsBySession.clear();
      redoPromptsBySession.clear();
      redoCounterBySession.clear();
      failNextUploads = 0;
      failUploadStatus = 500;
      failUploadDetail = "Simulated upload failure.";
      failNextListPaths = new Set();
      failListPaths = new Set();
      rejectFileNames = new Set();
      uploadRequestCounter = 0;
      runMode = "nulls";
      runStepMs = 200;
      failShotIndex = null;
      failLatestRunHttpStatus = null;
      failNextResultPatches = 0;
      sendJson(res, 200, { ok: true });
      return;
    }

    if (pathname === "/__mock/config" && req.method === "POST") {
      const cfg = await readJsonBody(req);
      if (typeof cfg.failNextUploads === "number") failNextUploads = cfg.failNextUploads;
      if (typeof cfg.failUploadStatus === "number") failUploadStatus = cfg.failUploadStatus;
      if (typeof cfg.failUploadDetail === "string") failUploadDetail = cfg.failUploadDetail;
      if (Array.isArray(cfg.rejectFileNames)) rejectFileNames = new Set(cfg.rejectFileNames);
      if (Array.isArray(cfg.failNextListPaths)) failNextListPaths = new Set(cfg.failNextListPaths);
      if (Array.isArray(cfg.failListPaths)) failListPaths = new Set(cfg.failListPaths);
      if (cfg.runMode === "nulls" || cfg.runMode === "verdicts" || cfg.runMode === "sorting") {
        runMode = cfg.runMode;
      }
      if (typeof cfg.runStepMs === "number") runStepMs = cfg.runStepMs;
      if (cfg.failShotIndex === null || typeof cfg.failShotIndex === "number") {
        failShotIndex = cfg.failShotIndex;
      }
      if (cfg.failLatestRunHttpStatus === null || typeof cfg.failLatestRunHttpStatus === "number") {
        failLatestRunHttpStatus = cfg.failLatestRunHttpStatus;
      }
      if (typeof cfg.failNextResultPatches === "number") {
        failNextResultPatches = cfg.failNextResultPatches;
      }
      sendJson(res, 200, {
        failNextUploads,
        failUploadStatus,
        failUploadDetail,
        rejectFileNames: Array.from(rejectFileNames),
        failNextListPaths: Array.from(failNextListPaths),
        failListPaths: Array.from(failListPaths),
        runMode,
        runStepMs,
        failShotIndex,
        failLatestRunHttpStatus,
        failNextResultPatches,
      });
      return;
    }

    if (pathname === "/__mock/stats" && req.method === "GET") {
      sendJson(res, 200, {
        sessionCount: sessions.size,
        uploadRequestCounter,
      });
      return;
    }

    // Optional legacy stubs for testing mixed dashboard responses
    if (pathname === "/api/sessions" || pathname === "/api/batches" || pathname === "/api/projects") {
      if (failListPaths.has(pathname)) {
        sendError(res, 503, `${pathname} temporarily unavailable.`);
        return;
      }
      if (failNextListPaths.has(pathname)) {
        failNextListPaths.delete(pathname);
        sendError(res, 503, `${pathname} temporarily unavailable.`);
        return;
      }
      if (STUB_LEGACY && req.method === "GET") {
        sendJson(res, 200, { items: [], total: 0 });
        return;
      }
      sendError(res, 404, "Not found.");
      return;
    }

    // GET /api/query-sessions
    if (pathname === "/api/query-sessions" && req.method === "GET") {
      if (failListPaths.has(pathname)) {
        sendError(res, 503, "Query sessions temporarily unavailable.");
        return;
      }
      if (failNextListPaths.has(pathname)) {
        failNextListPaths.delete(pathname);
        sendError(res, 503, "Query sessions temporarily unavailable.");
        return;
      }
      const limit = Math.max(0, Number(parsedUrl.searchParams.get("limit") ?? "50"));
      const offset = Math.max(0, Number(parsedUrl.searchParams.get("offset") ?? "0"));
      const sorted = Array.from(sessions.values()).sort(
        (a, b) => new Date(b.updated_at) - new Date(a.updated_at),
      );
      const sliced = sorted.slice(offset, offset + limit).map(serializeSummary);
      sendJson(res, 200, { items: sliced, total: sorted.length });
      return;
    }

    // POST /api/query-sessions
    if (pathname === "/api/query-sessions" && req.method === "POST") {
      const body = await readJsonBody(req).catch(() => ({}));
      const rawTitle = typeof body?.title === "string" ? body.title.trim() : "";
      const ts = nowIso();
      const session = {
        id: `q-${randomUUID().slice(0, 8)}`,
        title: rawTitle || "Untitled query session",
        created_at: ts,
        updated_at: ts,
        master_shots: [],
        shot_sheet: null,
        shots: [],
      };
      sessions.set(session.id, session);
      sendJson(res, 201, serializeSession(session));
      return;
    }

    // Match /api/query-sessions/:id/...
    const match = pathname.match(/^\/api\/query-sessions\/([^/]+)(?:\/(.*))?$/);
    if (!match) {
      sendError(res, 404, "Not found.");
      return;
    }

    const sessionId = decodeURIComponent(match[1]);
    const rest = match[2] || "";
    const session = sessions.get(sessionId);

    if (!session) {
      sendError(res, 404, "Query session not found.");
      return;
    }

    // GET /api/query-sessions/:id
    if (rest === "" && req.method === "GET") {
      sendJson(res, 200, serializeSession(session));
      return;
    }

    // PATCH /api/query-sessions/:id
    if (rest === "" && req.method === "PATCH") {
      const body = await readJsonBody(req).catch(() => null);
      const title = typeof body?.title === "string" ? body.title.trim() : "";
      if (!title) {
        sendError(res, 422, "Title cannot be empty.");
        return;
      }
      session.title = title;
      session.updated_at = nowIso();
      sendJson(res, 200, serializeSession(session));
      return;
    }

    // DELETE /api/query-sessions/:id
    if (rest === "" && req.method === "DELETE") {
      clearRunTimer(sessionId);
      runsBySession.delete(sessionId);
      for (const f of session.master_shots) fileBlobs.delete(f.id);
      for (const f of session.shots) fileBlobs.delete(f.id);
      if (session.shot_sheet) fileBlobs.delete(session.shot_sheet.id);
      sessions.delete(sessionId);
      sendNoContent(res);
      return;
    }

    // POST /api/query-sessions/:id/runs
    if (rest === "runs" && req.method === "POST") {
      if (session.shots.length === 0) {
        sendError(res, 409, "Add at least one shot before starting a check.");
        return;
      }
      const existingRun = runsBySession.get(sessionId);
      if (existingRun && (existingRun.status === "queued" || existingRun.status === "running")) {
        sendError(res, 409, "A check is already running for this session.");
        return;
      }

      const body = await readJsonBody(req).catch(() => ({}));
      const note = typeof body?.note === "string" ? body.note : "";
      const run = {
        id: `run-${randomUUID().slice(0, 8)}`,
        session_id: sessionId,
        note,
        status: "queued",
        total: session.shots.length,
        done: 0,
        error: "",
        created_at: nowIso(),
        finished_at: null,
        results: session.shots.map((shot) => ({
          file_id: shot.id,
          status: "waiting",
          error: "",
          width: readPngDimensions(fileBlobs.get(shot.id)?.bytes).width,
          height: readPngDimensions(fileBlobs.get(shot.id)?.bytes).height,
          detections: [],
          master_id: null,
          sort_status: null,
          not_detected: null,
          verdict: null,
          reason: "",
        })),
      };

      runsBySession.set(sessionId, run);
      scheduleRunProgress(sessionId);
      sendJson(res, 202, run);
      return;
    }

    // GET /api/query-sessions/:id/runs/latest
    if (rest === "runs/latest" && req.method === "GET") {
      if (failLatestRunHttpStatus !== null) {
        const status = failLatestRunHttpStatus;
        failLatestRunHttpStatus = null;
        res.writeHead(status, { "Access-Control-Allow-Origin": "*" });
        res.end("");
        return;
      }
      const latest = runsBySession.get(sessionId);
      if (!latest) {
        sendError(res, 404, "No check run found for this session.");
        return;
      }
      sendJson(res, 200, latest);
      return;
    }

    // PATCH /api/query-sessions/:id/runs/latest/results/:fileId
    const resultPatchMatch = rest.match(/^runs\/latest\/results\/([^/]+)$/);
    if (resultPatchMatch && req.method === "PATCH") {
      const latest = runsBySession.get(sessionId);
      if (!latest) {
        sendError(res, 404, "No check run found for this session.");
        return;
      }
      if (latest.status === "queued" || latest.status === "running") {
        sendError(res, 409, "Cannot edit results while a check run is active.");
        return;
      }
      if (failNextResultPatches > 0) {
        failNextResultPatches -= 1;
        sendError(res, 500, "Could not save verdict.");
        return;
      }
      const fileId = decodeURIComponent(resultPatchMatch[1]);
      const result = latest.results.find((r) => r.file_id === fileId);
      if (!result) {
        sendError(res, 404, "Shot result not found.");
        return;
      }
      const body = await readJsonBody(req).catch(() => ({}));
      if (Object.prototype.hasOwnProperty.call(body, "verdict")) {
        const v = body.verdict;
        if (v !== null && v !== "correct" && v !== "wrong" && v !== "redo") {
          sendError(res, 422, "Invalid verdict.");
          return;
        }
        result.verdict = v;
      }
      if (Object.prototype.hasOwnProperty.call(body, "reason")) {
        result.reason = typeof body.reason === "string" ? body.reason : "";
      }
      if (Object.prototype.hasOwnProperty.call(body, "master_id")) {
        result.master_id = body.master_id || null;
        result.sort_status = result.master_id ? "sorted" : null;
      }
      session.updated_at = nowIso();
      sendJson(res, 200, latest);
      return;
    }

    // GET /api/query-sessions/:id/redo-prompts
    if (rest === "redo-prompts" && req.method === "GET") {
      const list = redoPromptsBySession.get(sessionId) ?? [];
      sendJson(res, 200, { items: list });
      return;
    }

    // POST /api/query-sessions/:id/redo-prompts
    if (rest === "redo-prompts" && req.method === "POST") {
      const body = await readJsonBody(req).catch(() => ({}));
      const mode = body?.mode;
      const fileIds = Array.isArray(body?.file_ids) ? body.file_ids : [];
      const instruction = typeof body?.instruction === "string" ? body.instruction.trim() : "";

      if (mode !== "individual" && mode !== "batch") {
        sendError(res, 422, "Mode must be individual or batch.");
        return;
      }
      if (fileIds.length === 0) {
        sendError(res, 422, "Select at least one shot.");
        return;
      }

      const latest = runsBySession.get(sessionId);
      const resultByFile = new Map((latest?.results ?? []).map((r) => [r.file_id, r]));
      const list = redoPromptsBySession.get(sessionId) ?? [];
      redoPromptsBySession.set(sessionId, list);
      let seq = redoCounterBySession.get(sessionId) ?? 1;

      const makePrompt = (ids, masterId) => {
        const code = `R-${String(seq).padStart(3, "0")}`;
        seq += 1;
        const shotNames = ids
          .map((fid) => session.shots.find((s) => s.id === fid)?.name || fid)
          .join(", ");
        const ts = nowIso();
        const text = instruction
          ? `${instruction} (${shotNames})`
          : `Regenerate ${shotNames} to match the master shot.`;
        return {
          id: `prompt-${randomUUID().slice(0, 8)}`,
          code,
          mode,
          file_ids: ids,
          master_id: masterId ?? null,
          text,
          created_at: ts,
          updated_at: ts,
          takes: [],
        };
      };

      const created = [];
      if (mode === "batch") {
        if (fileIds.length < 2) {
          sendError(res, 422, "Batch needs 2 or more shots with the same master.");
          return;
        }
        const masters = fileIds.map((fid) => resultByFile.get(fid)?.master_id ?? null);
        if (masters.some((m) => m === null)) {
          sendError(res, 422, "Batch needs every ticked shot assigned to a master.");
          return;
        }
        if (new Set(masters).size > 1) {
          sendError(res, 422, "Batch needs all ticked shots to have the same master.");
          return;
        }
        created.push(makePrompt(fileIds, masters[0]));
      } else {
        for (const fid of fileIds) {
          created.push(makePrompt([fid], resultByFile.get(fid)?.master_id ?? null));
        }
      }

      redoCounterBySession.set(sessionId, seq);
      list.push(...created);
      session.updated_at = nowIso();
      sendJson(res, 201, { items: created });
      return;
    }

    // PATCH / DELETE /api/query-sessions/:id/redo-prompts/:promptId
    const promptMatch = rest.match(/^redo-prompts\/([^/]+)$/);
    if (promptMatch) {
      const promptId = decodeURIComponent(promptMatch[1]);
      const list = redoPromptsBySession.get(sessionId) ?? [];
      const idx = list.findIndex((p) => p.id === promptId);
      if (idx === -1) {
        sendError(res, 404, "Redo prompt not found.");
        return;
      }

      if (req.method === "PATCH") {
        const body = await readJsonBody(req).catch(() => ({}));
        if (typeof body?.text !== "string") {
          sendError(res, 422, "Text is required.");
          return;
        }
        list[idx].text = body.text;
        list[idx].updated_at = nowIso();
        sendJson(res, 200, list[idx]);
        return;
      }

      if (req.method === "DELETE") {
        const [removedPrompt] = list.splice(idx, 1);
        for (const t of removedPrompt.takes) fileBlobs.delete(t.id);
        sendNoContent(res);
        return;
      }
    }

    // POST /api/query-sessions/:id/redo-prompts/:promptId/takes
    const takeMatch = rest.match(/^redo-prompts\/([^/]+)\/takes$/);
    if (takeMatch && req.method === "POST") {
      const promptId = decodeURIComponent(takeMatch[1]);
      const list = redoPromptsBySession.get(sessionId) ?? [];
      const prompt = list.find((p) => p.id === promptId);
      if (!prompt) {
        sendError(res, 404, "Redo prompt not found.");
        return;
      }

      if (failNextUploads > 0) {
        failNextUploads -= 1;
        sendError(res, failUploadStatus, failUploadDetail);
        return;
      }

      const form = await readFormData(req);
      const files = form
        .getAll("files")
        .filter((entry) => entry && typeof entry.arrayBuffer === "function");

      const added = [];
      const rejected = [];
      let nextTakeNumber =
        prompt.takes.reduce((max, t) => Math.max(max, t.take ?? 1), 1) + 1;

      for (const file of files) {
        const check = validateImage(file);
        if (!check.valid) {
          rejected.push({ name: file.name || "file", reason: check.reason });
          continue;
        }
        const bytes = Buffer.from(await file.arrayBuffer());
        const fileId = `take-${randomUUID().slice(0, 8)}`;
        const mimeType = inferMime(file);
        const takeEntry = {
          take: nextTakeNumber,
          id: fileId,
          name: file.name,
          size_bytes: bytes.length,
          mime_type: mimeType,
          created_at: nowIso(),
          url: makeFileUrl(sessionId, fileId),
        };
        nextTakeNumber += 1;
        fileBlobs.set(fileId, { bytes, mimeType, name: file.name });
        prompt.takes.push(takeEntry);
        added.push(takeEntry);
      }

      prompt.updated_at = nowIso();
      sendJson(res, 200, { prompt, added, rejected });
      return;
    }

    // POST /api/query-sessions/:id/master-shots or /shots
    if ((rest === "master-shots" || rest === "shots") && req.method === "POST") {
      uploadRequestCounter += 1;
      if (failNextUploads > 0) {
        failNextUploads -= 1;
        sendError(res, failUploadStatus, failUploadDetail);
        return;
      }

      const form = await readFormData(req);
      const files = form
        .getAll("files")
        .filter((entry) => entry && typeof entry.arrayBuffer === "function");
      const kind = rest === "master-shots" ? "master" : "shot";
      const target = rest === "master-shots" ? session.master_shots : session.shots;

      const added = [];
      const rejected = [];

      for (const file of files) {
        const check = validateImage(file);
        if (!check.valid) {
          rejected.push({ name: file.name || "file", reason: check.reason });
          continue;
        }
        const bytes = Buffer.from(await file.arrayBuffer());
        const fileId = `${kind}-${randomUUID().slice(0, 8)}`;
        const mimeType = inferMime(file);
        const record = {
          id: fileId,
          name: file.name,
          kind,
          size_bytes: bytes.length,
          mime_type: mimeType,
          created_at: nowIso(),
          url: makeFileUrl(sessionId, fileId),
        };
        fileBlobs.set(fileId, { bytes, mimeType, name: file.name });
        target.push(record);
        added.push(serializeFile(record));
      }

      if (added.length > 0) {
        session.updated_at = nowIso();
      }

      sendJson(res, 200, {
        session: serializeSession(session),
        added,
        rejected,
      });
      return;
    }

    // PUT /api/query-sessions/:id/shot-sheet
    if (rest === "shot-sheet" && req.method === "PUT") {
      const form = await readFormData(req);
      const file = form.get("file");
      if (!file || typeof file.arrayBuffer !== "function") {
        sendError(res, 422, "A shot division sheet file is required.");
        return;
      }
      const check = validateSheet(file);
      if (!check.valid) {
        sendError(res, 422, check.reason);
        return;
      }

      if (session.shot_sheet) {
        fileBlobs.delete(session.shot_sheet.id);
      }

      const bytes = Buffer.from(await file.arrayBuffer());
      const fileId = `sheet-${randomUUID().slice(0, 8)}`;
      const mimeType = inferMime(file);
      const record = {
        id: fileId,
        name: file.name,
        kind: "sheet",
        size_bytes: bytes.length,
        mime_type: mimeType,
        created_at: nowIso(),
        url: makeFileUrl(sessionId, fileId),
      };
      fileBlobs.set(fileId, { bytes, mimeType, name: file.name });
      session.shot_sheet = record;
      session.updated_at = nowIso();

      sendJson(res, 200, serializeSession(session));
      return;
    }

    // /api/query-sessions/:id/files/:fileId
    const fileMatch = rest.match(/^files\/([^/]+)$/);
    if (fileMatch) {
      const fileId = decodeURIComponent(fileMatch[1]);

      if (req.method === "GET") {
        const blob = fileBlobs.get(fileId);
        if (!blob) {
          sendError(res, 404, "File not found.");
          return;
        }
        res.writeHead(200, {
          "Content-Type": blob.mimeType,
          "Content-Length": blob.bytes.length,
          "Access-Control-Allow-Origin": "*",
        });
        res.end(blob.bytes);
        return;
      }

      if (req.method === "DELETE") {
        let removed = false;
        const mIdx = session.master_shots.findIndex((f) => f.id === fileId);
        if (mIdx !== -1) {
          session.master_shots.splice(mIdx, 1);
          removed = true;
        }
        if (!removed) {
          const sIdx = session.shots.findIndex((f) => f.id === fileId);
          if (sIdx !== -1) {
            session.shots.splice(sIdx, 1);
            removed = true;
          }
        }
        if (!removed && session.shot_sheet && session.shot_sheet.id === fileId) {
          session.shot_sheet = null;
          removed = true;
        }

        if (!removed) {
          sendError(res, 404, "File not found.");
          return;
        }

        fileBlobs.delete(fileId);
        session.updated_at = nowIso();
        sendJson(res, 200, serializeSession(session));
        return;
      }
    }

    sendError(res, 404, "Not found.");
  } catch (err) {
    sendError(res, 500, err?.message || "Internal mock server error.");
  }
});

server.listen(PORT, HOST, () => {
  console.log(`Mock query API listening at http://${HOST}:${PORT}`);
});
