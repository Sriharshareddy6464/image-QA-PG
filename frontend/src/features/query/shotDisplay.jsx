import { useEffect, useId, useState } from "react";

export const VERDICT_META = {
  correct: {
    label: "Correct",
    block: "bg-sage",
    badge: "border-sage/50 bg-sage/10 text-sage",
    activeBtn: "border-sage bg-sage text-ink",
    box: "border-sage",
    tag: "bg-sage text-ink",
  },
  wrong: {
    label: "Wrong",
    block: "bg-ember",
    badge: "border-ember/50 bg-ember/10 text-ember",
    activeBtn: "border-ember bg-ember text-ink",
    box: "border-ember",
    tag: "bg-ember text-ink",
  },
  redo: {
    label: "Redo",
    block: "bg-amber",
    badge: "border-amber/50 bg-amber/10 text-amber",
    activeBtn: "border-amber bg-amber text-ink",
    box: "border-amber",
    tag: "bg-amber text-ink",
  },
  none: {
    label: "Not judged yet",
    block: "bg-muted/35",
    badge: "border-line bg-raised text-muted",
    activeBtn: "border-line bg-raised text-ivory",
    box: "border-amber",
    tag: "bg-amber text-ink",
  },
};

export const VERDICT_CHOICES = [
  { value: "correct", label: "Correct" },
  { value: "wrong", label: "Wrong" },
  { value: "redo", label: "Redo" },
];

export function clamp01(value) {
  const n = Number(value);
  if (!Number.isFinite(n)) return 0;
  return Math.min(1, Math.max(0, n));
}

export function normalizeXYWHBox(box) {
  if (!Array.isArray(box) || box.length !== 4) return null;
  const [rawX, rawY, rawW, rawH] = box.map(Number);
  if ([rawX, rawY, rawW, rawH].some((v) => !Number.isFinite(v))) return null;
  const left = clamp01(rawX);
  const top = clamp01(rawY);
  const width = Math.min(1 - left, Math.max(0, rawW));
  const height = Math.min(1 - top, Math.max(0, rawH));
  if (width <= 0 || height <= 0) return null;
  return { left, top, width, height };
}

export function verdictInfo(item) {
  if (item?.verdict === "correct") return VERDICT_META.correct;
  if (item?.verdict === "wrong") return VERDICT_META.wrong;
  if (item?.verdict === "redo") return VERDICT_META.redo;
  const status = item?.check_status ?? item?.status;
  if (status === "failed") {
    return {
      label: "Failed",
      block: "bg-ember/70",
      badge: "border-ember/50 bg-ember/10 text-ember",
      box: "border-ember",
      tag: "bg-ember text-ink",
    };
  }
  return VERDICT_META.none;
}

export function formatSortReason(code) {
  if (code === "background_runner_up_too_close") {
    return "Two masters look too similar";
  }
  if (code === "background_score_below_threshold") {
    return "No master looks close enough";
  }
  if (code === "too_little_background") {
    return "Too little background visible";
  }
  return "Could not be sorted";
}

export function resolveMasterDisplay(item, masterById) {
  if (!item) return { text: "Not sorted yet", sortNote: "", needsPicker: true };
  const masterName =
    item.master_id != null
      ? masterById.get(item.master_id)?.name ?? item.master_id
      : null;

  if (item.sort_status === "no_match") {
    return {
      text: "No match",
      sortNote: formatSortReason(item.sort_reason),
      needsPicker: true,
    };
  }
  if (item.sort_status === "unsure") {
    return {
      text: masterName ? `Not sure (${masterName})` : "Not sure",
      sortNote: formatSortReason(item.sort_reason),
      needsPicker: true,
    };
  }
  if (masterName) {
    return { text: masterName, sortNote: "", needsPicker: false };
  }
  return { text: "Not sorted yet", sortNote: "", needsPicker: true };
}

export function formatDetectedText(item) {
  const status = item?.check_status ?? item?.status;
  if (!item || status === "waiting" || status === "none" || status === "failed") return "—";
  const detections = Array.isArray(item.detections) ? item.detections : [];
  if (detections.length === 0) return "None";
  return detections
    .map((d) => {
      const label = d?.label || "object";
      return typeof d?.score === "number"
        ? `${label} (${Math.round(d.score * 100)}%)`
        : label;
    })
    .join(", ");
}

export function formatNotDetectedText(item) {
  if (!item || item.not_detected == null) return "—";
  if (!Array.isArray(item.not_detected) || item.not_detected.length === 0) {
    return "None";
  }
  return item.not_detected.join(", ");
}

export function getSolvedTake(prompt) {
  const takes = Array.isArray(prompt?.takes) ? prompt.takes : [];
  const solved = takes.filter((t) => t.verdict === "correct");
  if (solved.length === 0) return null;
  solved.sort((a, b) => b.take - a.take);
  return solved[0];
}

export function getPromptTextForTake(prompt, takeNumber) {
  const versions = Array.isArray(prompt?.versions) ? prompt.versions : [];
  if (versions.length === 0) return prompt?.text || "";
  const exact = versions.find((v) => v.for_take === takeNumber);
  if (exact) return exact.text;
  const earlier = versions
    .filter((v) => v.for_take <= takeNumber)
    .sort((a, b) => b.for_take - a.for_take);
  return earlier[0]?.text || prompt?.text || "";
}

export function DetectionBoxImage({
  src,
  alt,
  width,
  height,
  detections,
  item,
  maxHeightClass = "max-h-[62vh]",
}) {
  const info = verdictInfo(item);
  const status = item?.check_status ?? item?.status;
  const isFailed = status === "failed";
  const list = Array.isArray(detections) ? detections : [];
  const hasIntrinsicSize =
    typeof width === "number" && width > 0 && typeof height === "number" && height > 0;

  return (
    <div className="flex w-full items-center justify-center bg-ink p-4">
      <div className="relative inline-block max-w-full leading-none">
        <img
          src={src}
          alt={alt}
          loading="lazy"
          decoding="async"
          style={hasIntrinsicSize ? { aspectRatio: `${width} / ${height}` } : undefined}
          className={["block w-auto max-w-full rounded-sm", maxHeightClass].join(" ")}
        />

        {!isFailed && list.length > 0 ? (
          <div className="pointer-events-none absolute inset-0">
            {list.map((det, detIdx) => {
              const box = normalizeXYWHBox(det?.box);
              if (!box) return null;
              const labelText =
                typeof det?.score === "number"
                  ? `${det.label || "object"} ${Math.round(det.score * 100)}%`
                  : det?.label || "object";
              const placeInside = box.top < 0.08;
              const alignRight = box.left + box.width > 0.72;
              return (
                <div
                  key={`${det.label ?? "det"}-${detIdx}`}
                  style={{
                    left: `${box.left * 100}%`,
                    top: `${box.top * 100}%`,
                    width: `${box.width * 100}%`,
                    height: `${box.height * 100}%`,
                  }}
                  className={["absolute border-2", info.box].join(" ")}
                >
                  <span
                    className={[
                      "absolute whitespace-nowrap rounded-sm px-1.5 py-0.5 font-mono text-[10px] font-medium leading-none",
                      alignRight ? "right-[-2px]" : "left-[-2px]",
                      placeInside ? "top-0" : "bottom-full mb-0.5",
                      info.tag,
                    ].join(" ")}
                  >
                    {labelText}
                  </span>
                </div>
              );
            })}
          </div>
        ) : null}
      </div>
    </div>
  );
}

export function VerdictButtons({ value, ariaLabel, disabled = false, onSelect }) {
  return (
    <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label={ariaLabel}>
      {VERDICT_CHOICES.map((choice) => {
        const active = value === choice.value;
        const meta = VERDICT_META[choice.value];
        return (
          <button
            key={choice.value}
            type="button"
            disabled={disabled}
            aria-pressed={active}
            onClick={() => onSelect(active ? null : choice.value)}
            className={[
              "rounded-lg border px-3 py-1.5 font-mono text-[10px] uppercase tracking-[0.14em] transition disabled:cursor-not-allowed disabled:opacity-50",
              active
                ? meta.activeBtn
                : "border-line bg-raised/60 text-muted hover:border-ivory/40 hover:text-ivory",
            ].join(" ")}
          >
            {choice.label}
          </button>
        );
      })}
    </div>
  );
}

export function ReasonEditor({ serverReason, placeholder = "Short note about this shot", disabled = false, onSave }) {
  const inputId = useId();
  const normalizedServer = typeof serverReason === "string" ? serverReason : "";
  const [draft, setDraft] = useState(normalizedServer);
  const [savedNote, setSavedNote] = useState(false);

  useEffect(() => {
    setDraft(normalizedServer);
  }, [normalizedServer]);

  const dirty = draft !== normalizedServer;

  function commit() {
    if (disabled || !dirty) return;
    const trimmed = draft.trim();
    const result = onSave(trimmed);
    const markSaved = () => {
      setSavedNote(true);
      window.setTimeout(() => setSavedNote(false), 1800);
    };
    if (result && typeof result.then === "function") {
      result.then(markSaved, () => {});
    } else {
      markSaved();
    }
  }

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        commit();
      }}
      className="flex flex-wrap items-center gap-2"
    >
      <label
        htmlFor={inputId}
        className="shrink-0 font-mono text-[9.5px] uppercase tracking-[0.14em] text-muted"
      >
        Reason
      </label>
      <input
        id={inputId}
        type="text"
        disabled={disabled}
        value={draft}
        onChange={(event) => setDraft(event.target.value)}
        onBlur={commit}
        placeholder={placeholder}
        className="min-w-[160px] flex-1 rounded-lg border border-line bg-ink px-3 py-1.5 text-[12.5px] text-ivory placeholder:text-muted/60 focus:border-amber/60 focus:outline-none disabled:opacity-60"
      />
      {savedNote && !dirty ? (
        <span className="shrink-0 font-mono text-[9.5px] uppercase tracking-[0.14em] text-sage">
          Saved
        </span>
      ) : null}
      {dirty ? (
        <button
          type="submit"
          disabled={disabled}
          className="shrink-0 rounded-lg border border-line bg-raised px-3 py-1.5 font-mono text-[9.5px] uppercase tracking-[0.14em] text-ivory transition hover:border-amber/60 hover:text-amber disabled:opacity-50"
        >
          Save
        </button>
      ) : null}
    </form>
  );
}
