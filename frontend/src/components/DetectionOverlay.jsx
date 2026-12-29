import { useLayoutEffect, useRef, useState } from "react";
import {
  labelPlacement,
  normalizedBox,
  overlayStyleFor,
  paintOrder,
  visibleDetections,
} from "../utils/detectionGeometry";

function boxLabel(item) {
  return `${item.detection_id} · ${item.class} · ${Number(item.confidence ?? 0).toFixed(2)}`;
}

function DetectionLabel({ item, box, rejected, selected, onSelect, hostRef }) {
  const labelRef = useRef(null);
  const [position, setPosition] = useState(null);
  const reasons = rejected ? ` · ${(item.filter_reasons ?? []).join(", ")}` : "";

  useLayoutEffect(() => {
    const host = hostRef.current;
    const label = labelRef.current;
    if (!host || !label) return undefined;
    const update = () => {
      const hostRect = host.getBoundingClientRect();
      const labelRect = label.getBoundingClientRect();
      setPosition(labelPlacement(box, hostRect, { width: labelRect.width, height: labelRect.height }));
    };
    update();
    const observer = new ResizeObserver(update);
    observer.observe(host);
    observer.observe(label);
    return () => observer.disconnect();
  }, [box.left, box.top, box.width, box.height, hostRef]);

  return (
    <button
      ref={labelRef}
      type="button"
      onClick={() => onSelect?.(item.detection_id)}
      title={`${boxLabel(item)}${reasons}`}
      className={`absolute z-20 max-w-[calc(100%-4px)] rounded px-1 py-0.5 text-left font-mono text-[9px] leading-tight text-black shadow-[0_1px_2px_rgba(0,0,0,.9)] ${rejected ? "border border-dashed border-amber bg-amber/95" : "bg-sage/95"} ${selected ? "ring-2 ring-white" : ""}`}
      style={position ? { left: `${position.x}px`, top: `${position.y}px` } : { left: 0, top: 0, visibility: "hidden" }}
    >
      {boxLabel(item)}{reasons}
    </button>
  );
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
  const hostRef = useRef(null);
  const visible = visibleDetections(accepted, filtered, showFiltered, selectedId);
  // Paint large boxes first so an inner small box remains the top hit target.
  const ordered = paintOrder(visible);

  return (
    <div className="mt-2">
      <div ref={hostRef} className="relative w-full overflow-hidden rounded-md bg-black/30">
        <img src={imageSrc} alt={imageAlt} className="block h-auto w-full" />
        <svg
          className="absolute inset-0 h-full w-full overflow-visible"
          viewBox="0 0 1 1"
          preserveAspectRatio="none"
          aria-label="Object detection boxes"
          role="group"
        >
          {ordered.map((item) => {
            const box = normalizedBox(item.bbox_normalized ?? item.bbox);
            if (!box) return null;
            const selected = item.detection_id === selectedId;
            const rejected = item.decision === "filtered";
            const style = overlayStyleFor(selected, rejected);
            return (
              <g
                key={item.detection_id}
                data-detection-id={item.detection_id}
                data-decision={item.decision}
                role="button"
                tabIndex={0}
                aria-label={`${boxLabel(item)}${rejected ? ` · ${(item.filter_reasons ?? []).join(", ")}` : ""}`}
                aria-pressed={selected}
                onClick={() => onSelect?.(item.detection_id)}
                onKeyDown={(event) => {
                  if (event.key === "Enter" || event.key === " ") {
                    event.preventDefault();
                    onSelect?.(item.detection_id);
                  }
                }}
                style={{ cursor: "pointer" }}
              >
                <rect
                  x={box.left}
                  y={box.top}
                  width={box.width}
                  height={box.height}
                  fill={selected ? "rgba(255,190,70,.10)" : "transparent"}
                  stroke="#101820"
                  strokeWidth={style.strokeWidth + 2}
                  strokeDasharray={style.dashArray}
                  vectorEffect="non-scaling-stroke"
                  pointerEvents="all"
                />
                <rect
                  x={box.left}
                  y={box.top}
                  width={box.width}
                  height={box.height}
                  fill="transparent"
                  stroke={rejected ? "#f1b84b" : selected ? "#fff4c2" : "#9ee6b2"}
                  strokeWidth={style.strokeWidth}
                  strokeDasharray={style.dashArray}
                  vectorEffect="non-scaling-stroke"
                  pointerEvents="none"
                />
              </g>
            );
          })}
        </svg>
        {visible.map((item) => {
          const box = normalizedBox(item.bbox_normalized ?? item.bbox);
          if (!box) return null;
          const rejected = item.decision === "filtered";
          return (
            <DetectionLabel
              key={`label-${item.detection_id}`}
              item={item}
              box={box}
              rejected={rejected}
              selected={item.detection_id === selectedId}
              onSelect={onSelect}
              hostRef={hostRef}
            />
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
