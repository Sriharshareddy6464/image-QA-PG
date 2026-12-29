import { useEffect, useState } from "react";
import DetectionEvidence from "./DetectionEvidence";
import { analyzeImage, imageUrl, listAnalyses } from "../services/sessionApi";

const ROLE_LABELS = {
  character: "Character",
  environment: "Environment",
  mastershot: "Mastershot",
  generated: "Version",
};

const ASSET_ROLE_LABELS = {
  character_reference: "Character reference",
  environment_reference: "Environment reference",
  mastershot: "Mastershot",
  production_shot: "Production shot",
  document: "Document",
  other: "Other",
  unknown: "Unknown",
};

const CONTENT_LABELS = {
  indoor_scene: "indoor",
  outdoor_scene: "outdoor",
  architecture: "architecture",
  no_architecture: "no architecture",
  landscape: "landscape",
  no_landscape: "no landscape",
  photograph: "photograph",
  illustration: "illustration",
  daytime: "day",
  nighttime: "night",
  person_present: "person present",
  person_absent: "no person",
  document: "document",
  not_document: "not document",
};

function contentLabel(key) {
  return CONTENT_LABELS[key] ?? String(key).replaceAll("_", " ");
}

const STATUS_STYLE = {
  ready: "border-sage/40 text-sage",
  failed: "border-ember/45 text-ember",
  queued: "border-amber/40 text-amber",
  processing: "border-amber/40 text-amber",
};

function StatusChip({ status }) {
  return (
    <span
      className={[
        "rounded-full border px-2 py-0.5 font-mono text-[8.5px] uppercase tracking-[0.14em]",
        STATUS_STYLE[status] ?? "border-line text-muted",
      ].join(" ")}
    >
      {status ?? "not analyzed"}
    </span>
  );
}

function factLine(label, value) {
  if (value === null || value === undefined || value === "") return null;
  return (
    <p className="font-mono text-[9px] uppercase tracking-[0.12em] text-muted/70">
      <span className="text-muted/50">{label}: </span>
      {value}
    </p>
  );
}

function EvidenceFacts({ evidence }) {
  const palette = evidence?.colors?.dominant ?? [];
  const flags = evidence?.quality?.flags ?? [];
  const counts = evidence?.detections?.counts;
  const ocrText = evidence?.ocr?.text?.trim();
  const role = evidence?.asset_role;
  const classification = evidence?.classification;
  const confident = classification?.confident_labels ?? [];
  const uncertain = classification?.uncertain_labels ?? [];
  const people = classification?.person;
  const contentStatus = classification?.status;
  const modelId = classification?.model?.id ? ` · ${classification.model.id}` : "";

  return (
    <div className="mt-2 space-y-1">
      {palette.length ? (
        <div className="flex items-center gap-1.5">
          {palette.slice(0, 4).map((color) => (
            <span
              key={color.hex}
              title={`${color.hex} · ${Math.round((color.ratio ?? 0) * 100)}%`}
              className="h-3.5 w-6 rounded-sm border border-line/70"
              style={{ backgroundColor: color.hex }}
            />
          ))}
          <span className="font-mono text-[8.5px] uppercase tracking-[0.12em] text-muted/60">
            palette
          </span>
        </div>
      ) : null}
      {factLine(
        "role",
        role?.role
          ? `${ASSET_ROLE_LABELS[role.role] ?? role.role} · ${role.source ?? "metadata"}`
          : null,
      )}
      {factLine(
        "content",
        confident.length
          ? `${confident.map(contentLabel).join(", ")}${modelId}`
          : contentStatus && contentStatus !== "ok"
            ? contentStatus
            : confident.length === 0 && classification
              ? `uncertain${modelId}`
              : null,
      )}
      {factLine(
        "uncertain",
        uncertain.length ? uncertain.map(contentLabel).join(", ") : null,
      )}
      {factLine(
        "people",
        people?.count !== null && people?.count !== undefined
          ? `${people.count} (${people.count_source})`
          : people?.presence === "uncertain"
            ? "presence uncertain"
            : null,
      )}
      {factLine(
        "quality",
        flags.length
          ? flags.join(", ")
          : evidence?.quality?.usable === false
            ? "below threshold"
            : "clean",
      )}
      {factLine(
        "objects",
        evidence?.detections?.status === "ok" && counts
          ? `${counts.total} detected · ${counts.person} person`
          : evidence?.detections?.status,
      )}
      {factLine(
        "faces",
        evidence?.landmarks?.status === "ok"
          ? `${evidence.landmarks.faces} face(s)`
          : evidence?.landmarks?.status,
      )}
      {ocrText ? factLine("text", `${ocrText.slice(0, 90)}${ocrText.length > 90 ? "…" : ""}`) : null}
    </div>
  );
}

export default function AnalysisPanel({ sessionId, assets, disabled }) {
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [running, setRunning] = useState({});

  const assetCount = assets.length;
  const pending = items.some(
    (item) => item.status === "queued" || item.status === "processing",
  );

  useEffect(() => {
    let active = true;
    setLoading(true);
    listAnalyses(sessionId)
      .then((data) => {
        if (active) {
          setItems(data.items);
          setError("");
        }
      })
      .catch((err) => {
        if (active) setError(err.message);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [sessionId, assetCount]);

  useEffect(() => {
    if (!pending) return undefined;
    const timer = setInterval(() => {
      listAnalyses(sessionId)
        .then((data) => setItems(data.items))
        .catch(() => {});
    }, 2500);
    return () => clearInterval(timer);
  }, [pending, sessionId]);

  async function run(assetId) {
    setRunning((current) => ({ ...current, [assetId]: true }));
    setError("");
    try {
      await analyzeImage(sessionId, assetId);
      const data = await listAnalyses(sessionId);
      setItems(data.items);
    } catch (err) {
      setError(err.message);
    } finally {
      setRunning((current) => ({ ...current, [assetId]: false }));
    }
  }

  const byAsset = new Map(items.map((item) => [item.asset_id, item]));

  return (
    <div className="mt-5 space-y-2 rounded-xl border border-line bg-panel/70 p-4">
      <div className="flex items-baseline justify-between gap-2">
        <h2 className="eyebrow">Visual analysis</h2>
        <span className="font-mono text-[9px] uppercase tracking-[0.14em] text-muted/60">
          local CV
        </span>
      </div>
      <p className="text-[10.5px] leading-relaxed text-muted/70">
        Measured on-device: sharpness, color palette, objects, text and faces. The asset role
        comes from your upload category; visual content labels are measured locally from the
        image. No API key needed. These measurements never identify characters.
      </p>

      {error ? <p className="text-[11px] leading-relaxed text-ember/90">{error}</p> : null}

      {assetCount === 0 ? (
        <p className="rounded-lg border border-line/70 bg-ink/40 px-3 py-2.5 text-[10.5px] leading-relaxed text-muted/75">
          Upload a frame to see local measurements.
        </p>
      ) : (
        <div className="space-y-2">
          {assets.map((asset) => {
            const analysis = byAsset.get(asset.id);
            const evidence = analysis?.status === "ready" ? analysis.evidence : null;
            const busy = running[asset.id] || analysis?.status === "queued" || analysis?.status === "processing";
            return (
              <div key={asset.id} className="rounded-lg border border-line/70 bg-ink/40 px-3 py-2.5">
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <p className="truncate text-[11px] font-medium text-ivory">
                      {ROLE_LABELS[asset.role] ?? asset.role}
                    </p>
                    <p className="truncate font-mono text-[8.5px] uppercase tracking-[0.12em] text-muted/60">
                      {asset.filename}
                    </p>
                  </div>
                  <StatusChip status={analysis?.status} />
                </div>

                {evidence ? <EvidenceFacts evidence={evidence} /> : null}
                <DetectionEvidence
                  scope="query"
                  parentId={sessionId}
                  assetId={asset.id}
                  imageSrc={imageUrl(sessionId, asset.id)}
                  imageAlt={`${asset.filename} with object detection boxes`}
                  analysisStatus={analysis?.status}
                  accent="sage"
                  refreshKey={`${analysis?.status ?? "none"}:${analysis?.updated_at ?? ""}`}
                />
                {analysis?.status === "failed" ? (
                  <p className="mt-1.5 text-[10.5px] leading-relaxed text-ember/90">
                    {analysis.error ?? "Analysis failed."}
                  </p>
                ) : null}

                <div className="mt-2 flex items-center justify-between gap-2">
                  {evidence?.detections?.status !== "ok" ? (
                    <span className="font-mono text-[8.5px] uppercase tracking-[0.12em] text-muted/50">
                      YOLO optional
                    </span>
                  ) : (
                    <span />
                  )}
                  <button
                    type="button"
                    disabled={disabled || busy}
                    onClick={() => run(asset.id)}
                    className="rounded-md border border-line px-2 py-1 font-mono text-[8.5px] uppercase tracking-[0.14em] text-muted transition hover:border-amber/50 hover:text-amber disabled:cursor-not-allowed disabled:opacity-50"
                  >
                    {busy ? "Analyzing…" : analysis ? "Re-run" : "Analyze"}
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      )}

      {loading ? (
        <p className="font-mono text-[9px] uppercase tracking-[0.14em] text-muted/50">
          Loading analyses…
        </p>
      ) : null}
    </div>
  );
}
