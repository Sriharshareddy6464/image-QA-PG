import { useState } from "react";
import { labelPosition, normalizedBox } from "../utils/detectionGeometry";

function boxLabel(item) {
  return `${item.detection_id} · ${item.class} · ${Number(item.confidence ?? 0).toFixed(2)}`;
}

export default function DetectionOverlay({
  imageSrc,
  imageAlt,
  status,
  accepted = [],
  filtered = [],
  selectedId,
  onSelect,
}) {
  const [showFiltered, setShowFiltered] = useState(false);
  const visibleFiltered = showFiltered ? filtered : [];
  return (
    <div className="mt-2">
      <div className="relative w-full overflow-hidden rounded-md bg-black/30">
        <img src={imageSrc} alt={imageAlt} className="block h-auto w-full" />
        <svg
          className="pointer-events-none absolute inset-0 h-full w-full overflow-visible"
          viewBox="0 0 1 1"
          preserveAspectRatio="none"
          aria-label="Object detection boxes"
          role="img"
        >
          {[...accepted, ...visibleFiltered].map((item) => {
            const box = normalizedBox(item.bbox_normalized ?? item.bbox);
            if (!box) return null;
            const active = item.detection_id === selectedId;
            const rejected = item.decision === "filtered";
            return (
              <rect
                key={item.detection_id}
                x={box.left}
                y={box.top}
                width={box.width}
                height={box.height}
                fill={active ? "rgba(255,190,70,.12)" : "transparent"}
                stroke={rejected ? "#f1b84b" : active ? "#fff4c2" : "#9ee6b2"}
                strokeWidth={active ? 0.004 : 0.0025}
                vectorEffect="non-scaling-stroke"
                strokeDasharray={rejected ? "0.012 0.008" : undefined}
              />
            );
          })}
        </svg>
        {[...accepted, ...visibleFiltered].map((item) => {
          const box = normalizedBox(item.bbox_normalized ?? item.bbox);
          if (!box) return null;
          const position = labelPosition(box);
          const rejected = item.decision === "filtered";
          return (
            <button
              type="button"
              key={`label-${item.detection_id}`}
              onClick={() => onSelect?.(item.detection_id)}
              title={rejected ? `${boxLabel(item)} · ${(item.filter_reasons ?? []).join(", ")}` : boxLabel(item)}
              className={`absolute z-10 max-w-[96%] -translate-y-full truncate rounded px-1 py-0.5 text-left font-mono text-[9px] leading-tight text-black shadow ${rejected ? "border border-dashed border-amber bg-amber/90" : "bg-sage/95"} ${item.detection_id === selectedId ? "ring-2 ring-white" : ""}`}
              style={position}
            >
              {boxLabel(item)}{rejected ? ` · ${(item.filter_reasons ?? []).join(", ")}` : ""}
            </button>
          );
        })}
      </div>
      {filtered.length ? (
        <button
          type="button"
          aria-pressed={showFiltered}
          onClick={() => setShowFiltered((value) => !value)}
          className="mt-1 rounded border border-line px-1.5 py-0.5 font-mono text-[8px] uppercase tracking-[0.12em] text-muted hover:text-amber"
        >
          {showFiltered ? "Hide rejected boxes" : `Show ${filtered.length} rejected boxes`}
        </button>
      ) : null}
      {!accepted.length && status === "ok" ? (
        <p className="mt-1 font-mono text-[8px] uppercase tracking-[0.12em] text-muted/60">No accepted detections</p>
      ) : null}
      {status === "unavailable" || status === "disabled" ? (
        <p className="mt-1 font-mono text-[8px] uppercase tracking-[0.12em] text-amber/80">Detector unavailable</p>
      ) : null}
      {status === "failed" ? (
        <p className="mt-1 font-mono text-[8px] uppercase tracking-[0.12em] text-ember/80">Detection failed</p>
      ) : null}
      {status === "processing" || status === "queued" ? (
        <p className="mt-1 font-mono text-[8px] uppercase tracking-[0.12em] text-muted/60">Detection processing…</p>
      ) : null}
    </div>
  );
}
