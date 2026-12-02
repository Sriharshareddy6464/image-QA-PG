import { useEffect, useState } from "react";
import SiteHeader from "../components/SiteHeader";
import { KIND_LABELS } from "../data/batchFiles";
import {
  batchAssetUrl,
  getBatch,
  getIntelligence,
  listScenes,
} from "../services/batchApi";
import { batchStudioRoute, navigate, ROUTES } from "../router";

const STATUS_STYLE = {
  draft: "border-line text-muted",
  processing: "border-amber/50 text-amber",
  needs_review: "border-amber/50 text-amber",
  ready: "border-sage/40 text-sage",
};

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

function Stat({ label, value }) {
  return (
    <div className="rounded-lg border border-line/70 bg-ink/40 px-3 py-2">
      <dt className="font-mono text-[8.5px] uppercase tracking-[0.14em] text-muted/70">
        {label}
      </dt>
      <dd className="mt-0.5 font-mono text-[14px] tabular-nums text-ivory">{value}</dd>
    </div>
  );
}

export default function BatchDetail({ batchId }) {
  const [batch, setBatch] = useState(null);
  const [scenes, setScenes] = useState([]);
  const [intelligence, setIntelligence] = useState(null);
  const [status, setStatus] = useState("loading");
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    async function load() {
      setStatus("loading");
      setError("");
      try {
        const [detail, sceneList, intel] = await Promise.all([
          getBatch(batchId),
          listScenes(batchId),
          getIntelligence(batchId),
        ]);
        if (!active) return;
        setBatch(detail);
        setScenes(sceneList);
        setIntelligence(intel);
        setStatus("ready");
      } catch (err) {
        if (!active) return;
        setError(
          err.status === 404
            ? "This batch could not be found. It may have been deleted."
            : err.message,
        );
        setStatus("error");
      }
    }
    load();
    return () => {
      active = false;
    };
  }, [batchId]);

  return (
    <div className="min-h-screen">
      <SiteHeader />
      <main className="mx-auto max-w-5xl px-6 pb-24 pt-10">
        <button
          type="button"
          onClick={() => navigate(ROUTES.dashboard)}
          className="font-mono text-[9px] uppercase tracking-[0.16em] text-muted transition hover:text-amber"
        >
          ← Back to dashboard
        </button>

        {status === "loading" ? (
          <p className="mt-10 font-mono text-[10px] uppercase tracking-[0.16em] text-muted">
            Loading batch…
          </p>
        ) : status === "error" ? (
          <div className="mt-8 rounded-xl border border-ember/35 bg-ember/[0.06] px-5 py-5 text-[13px] leading-relaxed text-ember">
            {error}
          </div>
        ) : batch ? (
          <>
            <header className="mt-6 flex flex-wrap items-start justify-between gap-4">
              <div>
                <p className="eyebrow mb-3">Batch Session · {batch.batch_id}</p>
                <h1 className="font-display text-[38px] leading-tight text-ivory">
                  {batch.title}
                </h1>
                <p className="mt-2 font-mono text-[9px] uppercase tracking-[0.14em] text-muted/70">
                  Created {formatStamp(batch.created_at)} · Updated{" "}
                  {formatStamp(batch.updated_at)}
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <span
                  className={[
                    "rounded-full border px-2.5 py-1 font-mono text-[9px] uppercase tracking-[0.14em]",
                    STATUS_STYLE[batch.status] ?? "border-line text-muted",
                  ].join(" ")}
                >
                  {batch.status}
                </span>
                <button
                  type="button"
                  onClick={() => navigate(batchStudioRoute(batch.batch_id))}
                  className="rounded-lg bg-amber px-4 py-2 font-mono text-[9px] uppercase tracking-[0.16em] text-ink transition hover:bg-amber-soft"
                >
                  Open Batch Studio
                </button>
              </div>
            </header>

            <dl className="mt-6 grid grid-cols-2 gap-2 sm:grid-cols-4">
              <Stat label="Assets" value={batch.assets.length} />
              <Stat label="Scenes" value={batch.scene_count} />
              <Stat label="Prompts" value={batch.prompt_count} />
              <Stat label="Conflicts" value={batch.conflicts.length} />
            </dl>

            <section className="mt-8">
              <h2 className="eyebrow mb-3">Uploaded assets</h2>
              {batch.assets.length ? (
                <ul className="space-y-2">
                  {batch.assets.map((asset) => (
                    <li
                      key={asset.id}
                      className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-line bg-panel/70 px-3.5 py-2.5"
                    >
                      <div className="min-w-0">
                        <p className="truncate text-[12.5px] text-ivory">
                          {asset.original_filename}
                        </p>
                        <p className="mt-0.5 font-mono text-[8.5px] uppercase tracking-[0.13em] text-muted/65">
                          {KIND_LABELS[asset.kind] ?? asset.kind} · {asset.processing_status}
                          {asset.extracted_chars
                            ? ` · ${asset.extracted_chars.toLocaleString()} chars`
                            : ""}
                        </p>
                      </div>
                      <a
                        href={batchAssetUrl(batch.batch_id, asset.id)}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="rounded-md border border-line px-2 py-1 font-mono text-[8.5px] uppercase tracking-[0.14em] text-muted transition hover:border-amber/50 hover:text-amber"
                      >
                        Download
                      </a>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="rounded-lg border border-line bg-panel/60 px-4 py-4 text-[12.5px] text-muted">
                  No assets have been uploaded yet.
                </p>
              )}
            </section>

            <section className="mt-8">
              <h2 className="eyebrow mb-3">Resolved scenes</h2>
              {scenes.length ? (
                <ul className="space-y-2">
                  {scenes.map((scene) => (
                    <li
                      key={scene.id}
                      className="rounded-lg border border-line bg-panel/70 px-3.5 py-2.5"
                    >
                      <div className="flex flex-wrap items-baseline justify-between gap-2">
                        <p className="text-[12.5px] text-ivory">
                          Scene {scene.scene_index}
                          {scene.scene_heading ? ` — ${scene.scene_heading}` : ""}
                        </p>
                        <span className="font-mono text-[8.5px] uppercase tracking-[0.13em] text-muted/65">
                          {scene.time_of_day || "time unspecified"}
                        </span>
                      </div>
                      <p className="mt-1 text-[11.5px] leading-relaxed text-muted">
                        {scene.characters.length
                          ? scene.characters.join(", ")
                          : "No characters linked"}
                        {scene.environment_name ? ` · ${scene.environment_name}` : ""}
                      </p>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="rounded-lg border border-line bg-panel/60 px-4 py-4 text-[12.5px] text-muted">
                  No scenes resolved yet. Upload a script or shot workbook, then process the
                  batch in Batch Studio.
                </p>
              )}
            </section>

            {intelligence?.conflicts?.length ? (
              <section className="mt-8">
                <h2 className="eyebrow mb-3">Source conflicts</h2>
                <ul className="space-y-2">
                  {intelligence.conflicts.map((conflict, index) => (
                    <li
                      key={index}
                      className="rounded-lg border border-amber/35 bg-amber/[0.05] px-3.5 py-2.5 text-[12px] leading-relaxed text-amber/90"
                    >
                      {conflict.note || JSON.stringify(conflict)}
                    </li>
                  ))}
                </ul>
              </section>
            ) : null}
          </>
        ) : null}
      </main>
    </div>
  );
}
