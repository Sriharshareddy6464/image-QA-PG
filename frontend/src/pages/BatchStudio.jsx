import { useEffect, useRef, useState } from "react";
import DetectionEvidence from "../components/DetectionEvidence";
import NewSessionControl from "../components/NewSessionControl";
import SiteHeader from "../components/SiteHeader";
import { BATCH_CATEGORIES } from "../data/batchFiles";
import {
  activateBatchAsset,
  batchAssetUrl,
  generatePrompts,
  getBatch,
  getIntelligence,
  getScene,
  listJobs,
  listPrompts,
  listScenes,
  processBatch,
  removeBatchAsset,
  retryJob,
  sendBatchMessage,
  uploadBatchAsset,
} from "../services/batchApi";
import { batchStudioRoute, dashboardBatchRoute, navigate, ROUTES } from "../router";

const MAX_BYTES = 25 * 1024 * 1024;
const IMAGE_KINDS = new Set([
  "character_reference",
  "environment_reference",
  "mastershot_image",
]);

const STATUS_STYLE = {
  draft: "border-line text-muted",
  processing: "border-amber/50 text-amber",
  needs_review: "border-amber/50 text-amber",
  ready: "border-sage/40 text-sage",
  uploaded: "border-line text-muted",
  queued: "border-amber/40 text-amber",
  failed: "border-ember/45 text-ember",
  unsupported: "border-amber/40 text-amber",
  PASS: "border-sage/40 text-sage",
  WARNING: "border-amber/50 text-amber",
  NEEDS_REVIEW: "border-amber/50 text-amber",
  BLOCKED: "border-ember/45 text-ember",
};

function StatusChip({ status }) {
  return (
    <span
      className={[
        "rounded-full border px-2 py-0.5 font-mono text-[8.5px] uppercase tracking-[0.14em]",
        STATUS_STYLE[status] ?? "border-line text-muted",
      ].join(" ")}
    >
      {status}
    </span>
  );
}

function Spinner({ className = "h-4 w-4" }) {
  return (
    <svg viewBox="0 0 24 24" className={`${className} animate-spin`} aria-hidden="true">
      <circle cx="12" cy="12" r="9" stroke="currentColor" strokeWidth="2.5" opacity="0.25" fill="none" />
      <path d="M21 12a9 9 0 0 0-9-9" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" fill="none" />
    </svg>
  );
}

function ErrorBanner({ message, onDismiss }) {
  if (!message) return null;
  return (
    <div
      role="alert"
      className="mb-3 flex items-start justify-between gap-3 rounded-lg border border-ember/35 bg-ember/[0.07] px-4 py-3 text-[12.5px] leading-relaxed text-ember"
    >
      <span>{message}</span>
      <button
        type="button"
        onClick={onDismiss}
        className="shrink-0 font-mono text-[10px] uppercase tracking-[0.14em] text-ember/70 transition hover:text-ember"
      >
        Dismiss
      </button>
    </div>
  );
}

function formatStamp(iso) {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleString([], {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function formatSize(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function UploadButton({ kind, uploading, onPick }) {
  const inputRef = useRef(null);
  return (
    <>
      <button
        type="button"
        onClick={() => inputRef.current?.click()}
        disabled={uploading}
        className="inline-flex items-center gap-1.5 rounded-md border border-dashed border-line px-2.5 py-1.5 font-mono text-[8.5px] uppercase tracking-[0.14em] text-muted transition hover:border-amber/50 hover:text-amber disabled:cursor-not-allowed disabled:opacity-50"
      >
        {uploading ? <Spinner className="h-3 w-3" /> : null}
        {uploading ? "Uploading…" : "Upload"}
      </button>
      <input
        ref={inputRef}
        type="file"
        accept={kind.accept}
        className="hidden"
        aria-label={`Upload ${kind.label}`}
        onChange={(event) => {
          const picked = event.target.files?.[0];
          event.target.value = "";
          if (picked) onPick(picked);
        }}
      />
    </>
  );
}

function AssetRow({ batchId, asset, uploading, onReplace, onRemove, onActivate }) {
  const inputRef = useRef(null);
  return (
    <div className="rounded-lg border border-line/80 bg-ink/40 px-2.5 py-2">
      <div className="flex items-start justify-between gap-2">
        <p className="min-w-0 flex-1 truncate text-[11.5px] text-ivory" title={asset.original_filename}>
          {asset.original_filename}
        </p>
        <StatusChip status={asset.processing_status} />
      </div>
      <p className="mt-0.5 font-mono text-[8.5px] uppercase tracking-[0.12em] text-muted/60">
        {formatSize(asset.size_bytes)} · {formatStamp(asset.uploaded_at)}
        {asset.is_active ? " · active" : ""}
      </p>
      {asset.error ? (
        <p className="mt-1 text-[10.5px] leading-relaxed text-ember/90">{asset.error}</p>
      ) : null}
      {IMAGE_KINDS.has(asset.kind) ? (
        <DetectionEvidence
          scope="batch"
          parentId={batchId}
          assetId={asset.id}
          imageSrc={batchAssetUrl(batchId, asset.id)}
          imageAlt={`${asset.original_filename} with object detection boxes`}
          analysisStatus={asset.processing_status}
          accent="amber"
          refreshKey={`${asset.processing_status}:${asset.uploaded_at}`}
        />
      ) : null}
      <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
        <a
          href={batchAssetUrl(batchId, asset.id)}
          target="_blank"
          rel="noopener noreferrer"
          className="rounded border border-line px-1.5 py-0.5 font-mono text-[8px] uppercase tracking-[0.12em] text-muted transition hover:border-amber/50 hover:text-amber"
        >
          Download
        </a>
        <button
          type="button"
          onClick={() => inputRef.current?.click()}
          disabled={uploading}
          className="rounded border border-line px-1.5 py-0.5 font-mono text-[8px] uppercase tracking-[0.12em] text-muted transition hover:border-amber/50 hover:text-amber disabled:opacity-50"
        >
          Replace
        </button>
        {asset.is_active ? null : (
          <button
            type="button"
            onClick={onActivate}
            disabled={uploading}
            className="rounded border border-line px-1.5 py-0.5 font-mono text-[8px] uppercase tracking-[0.12em] text-muted transition hover:border-amber/50 hover:text-amber disabled:opacity-50"
          >
            Activate
          </button>
        )}
        <button
          type="button"
          onClick={onRemove}
          disabled={uploading}
          className="rounded border border-line px-1.5 py-0.5 font-mono text-[8px] uppercase tracking-[0.12em] text-muted transition hover:border-ember/50 hover:text-ember disabled:opacity-50"
        >
          Remove
        </button>
      </div>
      <input
        ref={inputRef}
        type="file"
        accept=".pdf,.docx,.txt,.md,.json,.xlsx,.csv,.jpg,.jpeg,.png,.webp"
        className="hidden"
        aria-label={`Replace ${asset.original_filename}`}
        onChange={(event) => {
          const picked = event.target.files?.[0];
          event.target.value = "";
          if (picked) onReplace(picked);
        }}
      />
    </div>
  );
}

export default function BatchStudio({ batchId, embedded = false }) {
  const [batch, setBatch] = useState(null);
  const [booting, setBooting] = useState(true);
  const [bootError, setBootError] = useState("");
  const [attempt, setAttempt] = useState(0);
  const [error, setError] = useState("");
  const [jobs, setJobs] = useState([]);
  const [scenes, setScenes] = useState([]);
  const [activeSceneRef, setActiveSceneRef] = useState(null);
  const [sceneDetail, setSceneDetail] = useState(null);
  const [sceneLoading, setSceneLoading] = useState(false);
  const [prompt, setPrompt] = useState(null);
  const [prompts, setPrompts] = useState([]);
  const [intelligence, setIntelligence] = useState(null);
  const [uploadingKind, setUploadingKind] = useState(null);
  const [processing, setProcessing] = useState(false);
  const [generating, setGenerating] = useState(false);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const chatEndRef = useRef(null);

  const busyJobs = jobs.some((job) => job.status === "queued" || job.status === "processing");

  async function reloadStructure() {
    const [detail, jobList, sceneList] = await Promise.all([
      getBatch(batchId),
      listJobs(batchId),
      listScenes(batchId),
    ]);
    setBatch(detail);
    setJobs(jobList);
    setScenes(sceneList);
    if (sceneList.length && !sceneList.some((scene) => String(scene.scene_index) === String(activeSceneRef))) {
      setActiveSceneRef(String(sceneList[0].scene_index));
    }
    return { detail, sceneList };
  }

  useEffect(() => {
    let active = true;
    setBooting(true);
    setBootError("");
    (async () => {
      try {
        const [detail, jobList, sceneList, promptList, intel] = await Promise.all([
          getBatch(batchId),
          listJobs(batchId),
          listScenes(batchId),
          listPrompts(batchId, 20),
          getIntelligence(batchId),
        ]);
        if (!active) return;
        setBatch(detail);
        setJobs(jobList);
        setScenes(sceneList);
        setPrompts(promptList);
        setIntelligence(intel);
        if (sceneList.length) setActiveSceneRef(String(sceneList[0].scene_index));
      } catch (err) {
        if (!active) return;
        setBootError(
          err.status === 404
            ? "This batch could not be found. It may have been deleted — open the Dashboard to pick another batch."
            : err.message,
        );
      } finally {
        if (active) setBooting(false);
      }
    })();
    return () => {
      active = false;
    };
  }, [batchId, attempt]);

  useEffect(() => {
    if (!busyJobs) return undefined;
    const timer = window.setInterval(async () => {
      try {
        const { sceneList } = await reloadStructure();
        if (sceneList.length) {
          setIntelligence(await getIntelligence(batchId));
        }
      } catch {
        // polling errors are surfaced by the next explicit action
      }
    }, 2000);
    return () => window.clearInterval(timer);
  }, [busyJobs, batchId, activeSceneRef]);

  useEffect(() => {
    if (!activeSceneRef) {
      setSceneDetail(null);
      return undefined;
    }
    let active = true;
    setSceneLoading(true);
    getScene(batchId, activeSceneRef)
      .then((detail) => {
        if (active) setSceneDetail(detail);
      })
      .catch((err) => {
        if (active) setError(err.message);
      })
      .finally(() => {
        if (active) setSceneLoading(false);
      });
    return () => {
      active = false;
    };
  }, [batchId, activeSceneRef, scenes.length]);

  const messages = batch?.messages ?? [];

  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages.length, busy]);

  async function handleUpload(categoryId, kindId, file, replaces) {
    if (file.size > MAX_BYTES) {
      setError("File exceeds the 25 MB limit.");
      return;
    }
    setUploadingKind(kindId);
    setError("");
    try {
      await uploadBatchAsset(batchId, {
        category: categoryId,
        kind: kindId,
        file,
        replaces,
      });
      await reloadStructure();
    } catch (err) {
      setError(err.message);
    } finally {
      setUploadingKind(null);
    }
  }

  async function handleRemove(asset) {
    if (!window.confirm(`Remove ${asset.original_filename} from this batch?`)) return;
    setError("");
    try {
      await removeBatchAsset(batchId, asset.id);
      await reloadStructure();
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleActivate(asset) {
    setError("");
    try {
      await activateBatchAsset(batchId, asset.id);
      await reloadStructure();
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleProcess() {
    setProcessing(true);
    setError("");
    try {
      await processBatch(batchId);
      await reloadStructure();
    } catch (err) {
      setError(err.message);
    } finally {
      setProcessing(false);
    }
  }

  async function handleRetry(job) {
    setError("");
    try {
      await retryJob(batchId, job.id);
      await reloadStructure();
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleGenerate() {
    if (!activeSceneRef) return;
    setGenerating(true);
    setError("");
    try {
      const created = await generatePrompts(batchId, activeSceneRef, "Generate batch prompts");
      setPrompt(created);
      setPrompts((prev) => [created, ...prev]);
    } catch (err) {
      setError(err.message);
    } finally {
      setGenerating(false);
    }
  }

  async function copyPrompt() {
    if (!prompt?.output_text) return;
    try {
      await navigator.clipboard.writeText(prompt.output_text);
    } catch {
      setError("Clipboard is unavailable in this browser.");
    }
  }

  function downloadPrompt() {
    if (!prompt?.output_text) return;
    const blob = new Blob([prompt.output_text], { type: "text/plain;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = `scene-${prompt.scene_index ?? activeSceneRef}-prompt.txt`;
    anchor.click();
    URL.revokeObjectURL(url);
  }

  async function handleSend() {
    const text = draft.trim();
    if (!text || busy) return;
    setBusy(true);
    setError("");
    setDraft("");
    try {
      const exchange = await sendBatchMessage(batchId, text);
      setBatch((prev) => ({
        ...prev,
        title:
          prev.title === "Untitled Batch"
            ? text.length > 64
              ? `${text.slice(0, 63)}…`
              : text
            : prev.title,
        messages: [...prev.messages, exchange.user_message, exchange.assistant_message],
      }));
      if (exchange.prompt) {
        setPrompt(exchange.prompt);
        setPrompts((prev) => [exchange.prompt, ...prev]);
      }
    } catch (err) {
      setError(err.message);
      setDraft(text);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className={embedded ? "min-h-full" : "min-h-screen"}>
      {!embedded ? (
        <SiteHeader
          right={
            <NewSessionControl
              label="New session"
              className="whitespace-nowrap rounded-lg border border-line px-3 py-1.5 font-mono text-[9px] uppercase tracking-[0.16em] text-muted transition hover:border-amber/50 hover:text-amber"
            />
          }
        />
      ) : null}

      {booting ? (
        <main className="mx-auto flex min-h-[60vh] max-w-6xl items-center justify-center px-6">
          <div className="flex items-center gap-3 text-muted">
            <Spinner />
            <span className="font-mono text-[10px] uppercase tracking-[0.18em]">
              Opening batch session…
            </span>
          </div>
        </main>
      ) : bootError ? (
        <main className="mx-auto flex min-h-[60vh] max-w-6xl items-center justify-center px-6">
          <div className="max-w-md rounded-xl border border-ember/35 bg-ember/[0.06] px-5 py-5 text-center">
            <p className="text-[13px] leading-relaxed text-ember">{bootError}</p>
            <div className="mt-4 flex flex-wrap items-center justify-center gap-2">
              <button
                type="button"
                onClick={() => {
                  setBooting(true);
                  setBootError("");
                  setAttempt((value) => value + 1);
                }}
                className="rounded-lg border border-ember/50 px-4 py-2 font-mono text-[10px] uppercase tracking-[0.16em] text-ember transition hover:bg-ember/10"
              >
                Retry
              </button>
              <button
                type="button"
                onClick={() => navigate(ROUTES.dashboard)}
                className="rounded-lg border border-line px-4 py-2 font-mono text-[10px] uppercase tracking-[0.16em] text-muted transition hover:border-amber/50 hover:text-amber"
              >
                Open Dashboard
              </button>
            </div>
          </div>
        </main>
      ) : batch ? (
        <main className="mx-auto grid max-w-6xl gap-6 px-6 pb-24 pt-8 lg:grid-cols-[360px_minmax(0,1fr)]">
          <aside className="space-y-4 lg:sticky lg:top-6 lg:self-start">
            <div className="rounded-xl border border-amber/35 bg-amber/[0.05] p-4">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <p className="eyebrow">Batch session</p>
                  <h1 className="mt-1 font-display text-[26px] leading-tight text-ivory">
                    {batch.title}
                  </h1>
                </div>
                <StatusChip status={batch.status} />
              </div>
              <p className="mt-2 font-mono text-[8.5px] uppercase tracking-[0.13em] text-muted/65">
                {batch.batch_id} · {batch.assets.length} assets · {batch.scene_count} scenes ·{" "}
                {batch.prompt_count} prompts
              </p>
              <div className="mt-3 flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  onClick={handleProcess}
                  disabled={processing || busyJobs}
                  className="rounded-lg bg-amber px-3.5 py-2 font-mono text-[9px] uppercase tracking-[0.16em] text-ink transition hover:bg-amber-soft disabled:cursor-not-allowed disabled:opacity-55"
                >
                  {processing || busyJobs ? "Processing…" : "Process batch"}
                </button>
                <button
                  type="button"
                  onClick={() => navigate(dashboardBatchRoute(batch.batch_id))}
                  className="rounded-lg border border-line px-3 py-2 font-mono text-[9px] uppercase tracking-[0.16em] text-muted transition hover:border-amber/50 hover:text-amber"
                >
                  Dashboard view
                </button>
              </div>
              <p className="mt-3 text-[10.5px] leading-relaxed text-muted/75">
                Document parsing and visual analysis run locally. Structured prompts never
                require an API key.
              </p>
            </div>

            {error ? <ErrorBanner message={error} onDismiss={() => setError("")} /> : null}

            {jobs.length ? (
              <section className="rounded-xl border border-line bg-panel/70 p-4">
                <div className="mb-2 flex items-center justify-between">
                  <h2 className="eyebrow">Processing queue</h2>
                  <span className="font-mono text-[8.5px] uppercase tracking-[0.13em] text-muted/60">
                    {jobs.filter((job) => job.status === "ready").length}/{jobs.length} ready
                  </span>
                </div>
                <ul className="space-y-1.5">
                  {jobs.slice(0, 8).map((job) => (
                    <li
                      key={job.id}
                      className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-line/70 bg-ink/40 px-2.5 py-1.5"
                    >
                      <div className="min-w-0">
                        <p className="font-mono text-[8.5px] uppercase tracking-[0.12em] text-muted/70">
                          {job.stage}
                          {job.asset_id ? ` · ${job.asset_id.slice(0, 6)}` : ""}
                          {job.duration_ms ? ` · ${job.duration_ms} ms` : ""}
                        </p>
                        {job.error ? (
                          <p className="mt-0.5 text-[10px] leading-relaxed text-ember/90">
                            {job.error}
                          </p>
                        ) : null}
                      </div>
                      <div className="flex items-center gap-1.5">
                        <StatusChip status={job.status} />
                        {job.status === "failed" ? (
                          <button
                            type="button"
                            onClick={() => handleRetry(job)}
                            className="rounded border border-ember/40 px-1.5 py-0.5 font-mono text-[8px] uppercase tracking-[0.12em] text-ember transition hover:bg-ember/10"
                          >
                            Retry
                          </button>
                        ) : null}
                      </div>
                    </li>
                  ))}
                </ul>
              </section>
            ) : null}

            <section className="rounded-xl border border-line bg-panel/70 p-4">
              <h2 className="eyebrow mb-3">Production assets</h2>
              <div className="space-y-4">
                {BATCH_CATEGORIES.map((category) => {
                  const categoryAssets = batch.assets.filter(
                    (asset) => asset.category === category.id,
                  );
                  return (
                    <div
                      key={category.id}
                      className="border-t border-line/70 pt-3.5 first:border-t-0 first:pt-0"
                    >
                      <h3 className="font-mono text-[9px] uppercase tracking-[0.15em] text-ivory/85">
                        {category.label}
                      </h3>
                      <p className="mt-0.5 text-[10.5px] leading-relaxed text-muted/70">
                        {category.description}
                      </p>
                      <div className="mt-2 space-y-2.5">
                        {category.kinds.map((kind) => {
                          const kindAssets = categoryAssets.filter(
                            (asset) => asset.kind === kind.id,
                          );
                          return (
                            <div key={kind.id}>
                              <div className="flex items-center justify-between gap-2">
                                <p className="text-[11.5px] text-ivory/90">
                                  {kind.label}
                                  <span className="ml-1.5 font-mono text-[8px] uppercase tracking-[0.12em] text-muted/55">
                                    {kind.hint}
                                  </span>
                                </p>
                                <UploadButton
                                  kind={kind}
                                  uploading={uploadingKind === kind.id}
                                  onPick={(file) =>
                                    handleUpload(category.id, kind.id, file, null)
                                  }
                                />
                              </div>
                              {kindAssets.length ? (
                                <div className="mt-1.5 space-y-1.5">
                                  {kindAssets.map((asset) => (
                                    <AssetRow
                                      key={asset.id}
                                      batchId={batch.batch_id}
                                      asset={asset}
                                      uploading={uploadingKind === kind.id}
                                      onReplace={(file) =>
                                        handleUpload(category.id, kind.id, file, asset.id)
                                      }
                                      onRemove={() => handleRemove(asset)}
                                      onActivate={() => handleActivate(asset)}
                                    />
                                  ))}
                                </div>
                              ) : null}
                            </div>
                          );
                        })}
                      </div>
                    </div>
                  );
                })}
              </div>
            </section>
          </aside>

          <section className="space-y-5">
            <div className="rounded-xl border border-line bg-panel/70 p-4">
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <h2 className="eyebrow">Scenes</h2>
                <span className="font-mono text-[8.5px] uppercase tracking-[0.13em] text-muted/60">
                  {scenes.length} resolved
                </span>
              </div>
              {scenes.length ? (
                <div className="mt-2.5 flex flex-wrap gap-1.5">
                  {scenes.map((scene) => {
                    const active = String(scene.scene_index) === String(activeSceneRef);
                    return (
                      <button
                        key={scene.id}
                        type="button"
                        onClick={() => setActiveSceneRef(String(scene.scene_index))}
                        aria-pressed={active}
                        className={[
                          "rounded-lg border px-2.5 py-1.5 text-left transition",
                          active
                            ? "border-amber/60 bg-amber/10 text-amber"
                            : "border-line text-muted hover:border-amber/40 hover:text-ivory",
                        ].join(" ")}
                      >
                        <span className="block font-mono text-[9px] uppercase tracking-[0.13em]">
                          Scene {scene.scene_index}
                        </span>
                        <span className="mt-0.5 block max-w-[180px] truncate text-[10.5px] opacity-80">
                          {scene.scene_heading || scene.location || "untitled"}
                        </span>
                      </button>
                    );
                  })}
                </div>
              ) : (
                <p className="mt-2 text-[12px] leading-relaxed text-muted">
                  No scenes yet. Upload a structured scene script, screenplay or shot
                  workbook, then press Process batch.
                </p>
              )}
            </div>

            {sceneDetail ? (
              <div className="rounded-xl border border-line bg-panel/70 p-4">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <h2 className="font-display text-[24px] leading-tight text-ivory">
                      Scene {sceneDetail.scene.scene_index}
                      {sceneDetail.scene.scene_heading
                        ? ` — ${sceneDetail.scene.scene_heading}`
                        : ""}
                    </h2>
                    <p className="mt-1 font-mono text-[9px] uppercase tracking-[0.13em] text-muted/65">
                      {sceneDetail.scene.location || "location unspecified"} ·{" "}
                      {sceneDetail.scene.time_of_day || "time unspecified"}
                    </p>
                  </div>
                  <div className="flex items-center gap-2">
                    <StatusChip status={sceneDetail.status} />
                    <button
                      type="button"
                      onClick={handleGenerate}
                      disabled={generating || sceneLoading}
                      className="rounded-lg bg-amber px-3.5 py-2 font-mono text-[9px] uppercase tracking-[0.16em] text-ink transition hover:bg-amber-soft disabled:cursor-not-allowed disabled:opacity-55"
                    >
                      {generating ? "Generating…" : "Generate prompts"}
                    </button>
                  </div>
                </div>

                {sceneDetail.scene.description ? (
                  <p className="mt-3 text-[12.5px] leading-relaxed text-ivory/80">
                    {sceneDetail.scene.description}
                  </p>
                ) : null}

                <div className="mt-3 grid gap-2 sm:grid-cols-2">
                  <div className="rounded-lg border border-line/70 bg-ink/40 px-3 py-2">
                    <p className="font-mono text-[8.5px] uppercase tracking-[0.13em] text-muted/60">
                      Characters
                    </p>
                    <p className="mt-1 text-[11.5px] leading-relaxed text-ivory/85">
                      {sceneDetail.characters.length
                        ? sceneDetail.characters.map((character) => character.name).join(", ")
                        : "None linked"}
                    </p>
                  </div>
                  <div className="rounded-lg border border-line/70 bg-ink/40 px-3 py-2">
                    <p className="font-mono text-[8.5px] uppercase tracking-[0.13em] text-muted/60">
                      Environment
                    </p>
                    <p className="mt-1 text-[11.5px] leading-relaxed text-ivory/85">
                      {sceneDetail.environment?.name || "Not resolved"}
                    </p>
                  </div>
                </div>

                {sceneDetail.shots.length ? (
                  <div className="mt-3 overflow-x-auto">
                    <table className="w-full min-w-[520px] border-collapse text-left">
                      <thead>
                        <tr className="border-b border-line/70 font-mono text-[8.5px] uppercase tracking-[0.12em] text-muted/60">
                          <th className="py-1.5 pr-2 font-normal">Shot</th>
                          <th className="py-1.5 pr-2 font-normal">Type</th>
                          <th className="py-1.5 pr-2 font-normal">Angle</th>
                          <th className="py-1.5 pr-2 font-normal">Movement</th>
                          <th className="py-1.5 font-normal">Action</th>
                        </tr>
                      </thead>
                      <tbody>
                        {sceneDetail.shots.map((shot) => (
                          <tr key={shot.id} className="border-b border-line/40 text-[11px]">
                            <td className="py-1.5 pr-2 font-mono text-[10px] text-amber/85">
                              {shot.shot_key || shot.shot_index}
                            </td>
                            <td className="py-1.5 pr-2 text-ivory/80">{shot.shot_type || "—"}</td>
                            <td className="py-1.5 pr-2 text-ivory/80">
                              {shot.camera_angle || "—"}
                            </td>
                            <td className="py-1.5 pr-2 text-ivory/80">
                              {shot.camera_movement || "—"}
                            </td>
                            <td className="py-1.5 text-ivory/80">{shot.action || "—"}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ) : (
                  <p className="mt-3 rounded-lg border border-amber/30 bg-amber/[0.05] px-3 py-2 text-[11px] leading-relaxed text-amber/85">
                    No production-shot rows match this scene; camera details stay unspecified
                    instead of being invented.
                  </p>
                )}

                {sceneDetail.warnings.length ? (
                  <ul className="mt-3 space-y-1">
                    {sceneDetail.warnings.map((warning) => (
                      <li
                        key={warning}
                        className="rounded border border-line/70 bg-ink/40 px-2.5 py-1.5 text-[10.5px] leading-relaxed text-muted/85"
                      >
                        {warning}
                      </li>
                    ))}
                  </ul>
                ) : null}
              </div>
            ) : null}

            <div className="rounded-xl border border-line bg-panel/70 p-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="eyebrow">Prompt output</h2>
                <div className="flex items-center gap-1.5">
                  <button
                    type="button"
                    onClick={copyPrompt}
                    disabled={!prompt}
                    className="rounded-md border border-line px-2 py-1 font-mono text-[8.5px] uppercase tracking-[0.14em] text-muted transition hover:border-amber/50 hover:text-amber disabled:opacity-45"
                  >
                    Copy
                  </button>
                  <button
                    type="button"
                    onClick={downloadPrompt}
                    disabled={!prompt}
                    className="rounded-md border border-line px-2 py-1 font-mono text-[8.5px] uppercase tracking-[0.14em] text-muted transition hover:border-amber/50 hover:text-amber disabled:opacity-45"
                  >
                    Download
                  </button>
                </div>
              </div>
              {prompt ? (
                <>
                  <p className="mt-2 flex flex-wrap items-center gap-2 font-mono text-[8.5px] uppercase tracking-[0.13em] text-muted/60">
                    <StatusChip status={prompt.status} />
                    Scene {prompt.scene_index ?? activeSceneRef} ·{" "}
                    {formatStamp(prompt.created_at)}
                  </p>
                  <pre className="mt-2 max-h-[420px] overflow-auto whitespace-pre-wrap rounded-lg border border-line/70 bg-ink/50 px-3.5 py-3 font-mono text-[10.5px] leading-relaxed text-ivory/85">
                    {prompt.output_text}
                  </pre>
                </>
              ) : (
                <p className="mt-2 text-[12px] leading-relaxed text-muted">
                  Select a scene and press Generate prompts to build the six-section batch
                  prompt: instruction, rules, reference list, prompt 1, prompt N and negative
                  prompt.
                </p>
              )}

              {prompts.length > 1 ? (
                <div className="mt-3">
                  <p className="font-mono text-[8.5px] uppercase tracking-[0.13em] text-muted/60">
                    Prompt history
                  </p>
                  <ul className="mt-1.5 space-y-1">
                    {prompts.slice(0, 8).map((item) => (
                      <li key={item.id}>
                        <button
                          type="button"
                          onClick={() => setPrompt(item)}
                          className="flex w-full items-center justify-between gap-2 rounded border border-line/60 px-2.5 py-1.5 text-left text-[10.5px] text-muted transition hover:border-amber/40 hover:text-ivory"
                        >
                          <span>
                            Scene {item.scene_index ?? "?"} · {item.status} ·{" "}
                            {formatStamp(item.created_at)}
                          </span>
                          <span className="font-mono text-[8px] uppercase tracking-[0.12em] text-muted/50">
                            view
                          </span>
                        </button>
                      </li>
                    ))}
                  </ul>
                </div>
              ) : null}
            </div>

            {intelligence?.conflicts?.length ? (
              <div className="rounded-xl border border-amber/35 bg-amber/[0.05] p-4">
                <h2 className="eyebrow mb-2">Source conflicts</h2>
                <ul className="space-y-1.5">
                  {intelligence.conflicts.map((conflict, index) => (
                    <li key={index} className="text-[11px] leading-relaxed text-amber/90">
                      {conflict.note || JSON.stringify(conflict)}
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}

            <div className="rounded-xl border border-line bg-panel/70 p-4">
              <div className="flex items-baseline justify-between gap-2">
                <h2 className="eyebrow">Batch conversation</h2>
                <span className="font-mono text-[8.5px] uppercase tracking-[0.13em] text-muted/60">
                  {messages.length} messages
                </span>
              </div>
              <div className="mt-3 max-h-[320px] space-y-2.5 overflow-auto pr-1">
                {messages.length ? (
                  messages.map((message) => (
                    <div
                      key={message.id}
                      className={[
                        "rounded-lg border px-3 py-2 text-[11.5px] leading-relaxed whitespace-pre-wrap",
                        message.role === "user"
                          ? "border-amber/30 bg-amber/[0.05] text-ivory/90"
                          : "border-line bg-ink/40 text-ivory/80",
                      ].join(" ")}
                    >
                      <p className="mb-1 font-mono text-[8px] uppercase tracking-[0.13em] text-muted/55">
                        {message.role === "user" ? "You" : "IMG QA"}
                      </p>
                      {message.text}
                    </div>
                  ))
                ) : (
                  <p className="text-[11.5px] leading-relaxed text-muted">
                    Ask for the scene list, a scene summary, or “Generate a batch prompt for
                    scene 1”.
                  </p>
                )}
                <div ref={chatEndRef} />
              </div>
              <div className="mt-3 flex items-end gap-2">
                <textarea
                  value={draft}
                  onChange={(event) => setDraft(event.target.value)}
                  onKeyDown={(event) => {
                    if (event.key === "Enter" && !event.shiftKey) {
                      event.preventDefault();
                      handleSend();
                    }
                  }}
                  rows={2}
                  placeholder="Generate a batch prompt for scene 1…"
                  className="min-h-[44px] flex-1 resize-none rounded-lg border border-line bg-ink/60 px-3 py-2 text-[12px] text-ivory placeholder:text-muted/50 focus:border-amber/50 focus:outline-none"
                />
                <button
                  type="button"
                  onClick={handleSend}
                  disabled={busy || !draft.trim()}
                  className="rounded-lg bg-amber px-3.5 py-2 font-mono text-[9px] uppercase tracking-[0.16em] text-ink transition hover:bg-amber-soft disabled:cursor-not-allowed disabled:opacity-55"
                >
                  {busy ? "…" : "Send"}
                </button>
              </div>
            </div>
          </section>
        </main>
      ) : null}

      <footer className="border-t border-line/70">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-2 px-6 py-5 font-mono text-[9px] uppercase tracking-[0.16em] text-muted/60">
          <span>IMG QA · Batch session studio</span>
          <span>Local CV + deterministic prompts · v0.7</span>
        </div>
      </footer>
    </div>
  );
}
