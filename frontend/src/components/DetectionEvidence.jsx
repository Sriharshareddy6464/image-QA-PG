import { useEffect, useState } from "react";
import {
  getAssetDetectionRun,
  getAssetDetections,
  listAssetDetectionRuns,
} from "../services/batchApi";
import {
  getImageDetectionRun,
  getImageDetections,
  listImageDetectionRuns,
} from "../services/sessionApi";
import DetectionOverlay from "./DetectionOverlay";

const ACCENTS = {
  sage: {
    text: "text-sage",
    border: "border-sage/40",
    hover: "hover:border-sage/50 hover:text-sage",
  },
  amber: {
    text: "text-amber",
    border: "border-amber/45",
    hover: "hover:border-amber/50 hover:text-amber",
  },
};

const STATUS_STYLE = {
  ok: "border-sage/40 text-sage",
  disabled: "border-line text-muted",
  skipped: "border-line text-muted",
  unavailable: "border-amber/45 text-amber",
  failed: "border-ember/45 text-ember",
};

function formatTimestamp(iso) {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleString([], {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}

function formatConfidence(value) {
  if (typeof value !== "number" || Number.isNaN(value)) return "—";
  return value.toFixed(2);
}

function bboxText(bbox) {
  if (!Array.isArray(bbox) || bbox.length !== 4) return "—";
  return bbox.map((value) => (typeof value === "number" ? value.toFixed(1) : "—")).join(", ");
}

function DetectionItem({ item, selected, onClick }) {
  return (
    <li>
      <button
        type="button"
        aria-pressed={selected}
        onClick={onClick}
        className={`block w-full rounded border bg-ink/50 px-2 py-1.5 text-left ${selected ? "border-amber ring-1 ring-amber/70" : "border-line/60"}`}
      >
        <span className="flex flex-wrap items-center justify-between gap-1.5">
          <span className="font-mono text-[9px] uppercase tracking-[0.12em] text-ivory/90">
            {item.detection_id} · {item.class} · {item.category_group}
          </span>
          <span className="font-mono text-[8.5px] uppercase tracking-[0.12em] text-muted/70">
            conf {formatConfidence(item.confidence)}
          </span>
        </span>
        <span className="mt-0.5 block font-mono text-[8.5px] text-muted/65">
          source px [{bboxText(item.bbox_source_pixels)}] · area{" "}
          {typeof item.area_ratio === "number" ? item.area_ratio.toFixed(4) : "—"}
          {item.decision === "filtered" && item.filter_reasons?.length
            ? ` · filtered: ${item.filter_reasons.join(", ")}`
            : ""}
        </span>
      </button>
    </li>
  );
}

export default function DetectionEvidence({
  scope,
  parentId,
  assetId,
  imageSrc,
  imageAlt = "Original image with object detection boxes",
  analysisStatus,
  accent = "sage",
  refreshKey = "",
}) {
  const [evidence, setEvidence] = useState(null);
  const [runs, setRuns] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [expanded, setExpanded] = useState(false);
  const [historyBusy, setHistoryBusy] = useState(false);
  const [selectedId, setSelectedId] = useState(null);

  useEffect(() => {
    setSelectedId(null);
  }, [evidence?.selected_run_id]);

  const palette = ACCENTS[accent] ?? ACCENTS.sage;

  const loadRunList = () =>
    scope === "query"
      ? listImageDetectionRuns(parentId, assetId)
      : listAssetDetectionRuns(parentId, assetId);
  const loadDetections = (runId) =>
    scope === "query"
      ? getImageDetections(parentId, assetId, runId)
      : getAssetDetections(parentId, assetId, runId);
  const loadRun = (runId) =>
    scope === "query"
      ? getImageDetectionRun(parentId, assetId, runId)
      : getAssetDetectionRun(parentId, assetId, runId);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError("");
    (async () => {
      try {
        const runList = await loadRunList();
        if (!active) return;
        setRuns(runList.items ?? []);
        if (!runList.items?.length) {
          setEvidence(null);
          return;
        }
        const latest = await loadDetections(null);
        if (active) setEvidence(latest);
      } catch (err) {
        if (!active) return;
        if (err.status === 404) {
          setEvidence(null);
          setRuns([]);
        } else {
          setError(err.message);
        }
      } finally {
        if (active) setLoading(false);
      }
    })();
    return () => {
      active = false;
    };
  }, [scope, parentId, assetId, refreshKey]);

  async function selectRun(runId) {
    setHistoryBusy(true);
    setError("");
    try {
      const detail = await loadRun(runId);
      setEvidence(detail);
    } catch (err) {
      setError(err.message);
    } finally {
      setHistoryBusy(false);
    }
  }

  if (loading && !evidence) {
    return (
      <div>
        {imageSrc ? <DetectionOverlay imageSrc={imageSrc} imageAlt={imageAlt} status="processing" /> : null}
        <p className="mt-1 font-mono text-[8.5px] uppercase tracking-[0.12em] text-muted/50">Loading detection evidence…</p>
      </div>
    );
  }

  if (error) {
    return (
      <div>
        {imageSrc ? <DetectionOverlay imageSrc={imageSrc} imageAlt={imageAlt} status="failed" /> : null}
        <p className="mt-1 text-[10px] leading-relaxed text-ember/90">Detection evidence: {error}</p>
      </div>
    );
  }

  if (!evidence?.run) {
    return (
      <div>
        {imageSrc ? <DetectionOverlay imageSrc={imageSrc} imageAlt={imageAlt} status={analysisStatus === "queued" || analysisStatus === "processing" ? "processing" : analysisStatus === "failed" ? "failed" : analysisStatus === "ready" ? "unavailable" : "idle"} /> : null}
        <p className="mt-1 font-mono text-[8.5px] uppercase tracking-[0.12em] text-muted/50">No object detection evidence yet</p>
      </div>
    );
  }

  const run = evidence.run;
  const counts = run.counts ?? {};
  const byGroup = counts.by_group ?? {};
  const threshold = run.thresholds?.acceptance_confidence;
  const accepted = evidence.detections ?? [];
  const filtered = evidence.filtered_detections ?? [];
  const degraded = run.status !== "ok" || run.readiness?.status !== "ready";
  const modelLabel = run.model_name || run.model_id || run.model || "detector";
  const imageStatus = run.status === "ok" ? "ok" : run.status;

  return (
    <div className={`mt-2 rounded-lg border ${palette.border} bg-ink/40 px-2.5 py-2`}>
      <div className="flex flex-wrap items-center justify-between gap-1.5">
        <span className="font-mono text-[8.5px] uppercase tracking-[0.13em] text-muted/70">
          Object detection
        </span>
        <span
          className={[
            "rounded-full border px-2 py-0.5 font-mono text-[8px] uppercase tracking-[0.14em]",
            STATUS_STYLE[run.status] ?? "border-line text-muted",
          ].join(" ")}
        >
          {run.status}
          {degraded && run.status === "ok" ? " · degraded" : ""}
        </span>
      </div>
      <p className="mt-1 font-mono text-[8.5px] uppercase tracking-[0.12em] text-muted/70">
        {modelLabel} v{run.model_version} · pipeline {run.pipeline_version} · {run.device || "cpu"}
      </p>
      {run.status === "ok" ? (
        <p className="mt-0.5 font-mono text-[8.5px] text-muted/70">
          {counts.total ?? accepted.length} accepted · {counts.person ?? 0} person
          {Object.entries(byGroup)
            .filter(([group]) => group !== "person")
            .map(([group, value]) => ` · ${group} ${value}`)
            .join("")}
          {typeof threshold === "number" ? ` · conf ≥ ${threshold.toFixed(2)}` : ""}
          {counts.filtered ? ` · ${counts.filtered} filtered` : ""}
        </p>
      ) : null}
      {degraded && run.error ? (
        <p className="mt-1 text-[10px] leading-relaxed text-amber/90">
          {run.error}
          {run.error_code ? ` (${run.error_code})` : ""}
        </p>
      ) : null}
      {imageSrc ? (
        <DetectionOverlay
          imageSrc={imageSrc}
          imageAlt={imageAlt}
          status={imageStatus}
          accepted={accepted}
          filtered={filtered}
          selectedId={selectedId}
          onSelect={setSelectedId}
        />
      ) : null}
      <p className="mt-1 font-mono text-[8px] text-muted/55">Person boxes show generic detections only; they do not identify characters.</p>
      <div className="mt-1 flex flex-wrap items-center justify-between gap-1.5">
        <span className="font-mono text-[8px] uppercase tracking-[0.12em] text-muted/55">
          {formatTimestamp(run.created_at)}
          {run.job_attempt ? ` · attempt ${run.job_attempt}` : ""}
        </span>
        <div className="flex flex-wrap items-center gap-1.5">
          {runs.length > 1 ? (
            <select
              aria-label="Detection run history"
              value={evidence.selected_run_id}
              disabled={historyBusy}
              onChange={(event) => selectRun(event.target.value)}
              className="rounded border border-line bg-ink px-1.5 py-0.5 font-mono text-[8px] uppercase tracking-[0.1em] text-muted"
            >
              {runs.map((item, index) => (
                <option key={item.id} value={item.id}>
                  {index === 0 ? "latest · " : ""}
                  {formatTimestamp(item.created_at)} · {item.status}
                </option>
              ))}
            </select>
          ) : null}
          {accepted.length || filtered.length || run.status !== "ok" ? (
            <button
              type="button"
              aria-expanded={expanded}
              onClick={() => setExpanded((value) => !value)}
              className={[
                "rounded border border-line px-1.5 py-0.5 font-mono text-[8px] uppercase tracking-[0.12em] text-muted transition",
                palette.hover,
              ].join(" ")}
            >
              {expanded ? "Hide detections" : "Inspect detections"}
            </button>
          ) : null}
        </div>
      </div>
      {expanded ? (
        <div className="mt-1.5 space-y-1.5">
          {accepted.length ? (
            <ul className="space-y-1">
              {accepted.map((item) => (
                <DetectionItem
                  key={item.id}
                  item={item}
                  selected={item.detection_id === selectedId}
                  onClick={() => setSelectedId(item.detection_id)}
                />
              ))}
            </ul>
          ) : (
            <p className="font-mono text-[8.5px] uppercase tracking-[0.12em] text-muted/55">
              {run.status === "ok"
                ? "No accepted detections in this run"
                : "No detections — detector did not complete successfully"}
            </p>
          )}
          {filtered.length ? (
            <details>
              <summary className="cursor-pointer font-mono text-[8.5px] uppercase tracking-[0.12em] text-muted/60">
                {filtered.length} filtered candidate{filtered.length === 1 ? "" : "s"}
              </summary>
              <ul className="mt-1 space-y-1">
                {filtered.map((item) => (
                  <DetectionItem
                    key={item.id}
                    item={item}
                    selected={item.detection_id === selectedId}
                    onClick={() => setSelectedId(item.detection_id)}
                  />
                ))}
              </ul>
            </details>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
