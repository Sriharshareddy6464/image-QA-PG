import { useEffect, useRef, useState } from "react";

const ACCEPTED_TYPES = ["image/jpeg", "image/png", "image/webp"];
const MAX_BYTES = 10 * 1024 * 1024;

function formatBytes(bytes) {
  if (bytes >= 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  return `${Math.max(1, Math.round(bytes / 1024))} KB`;
}

function ImageIcon() {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.25"
      className="h-5 w-5"
      aria-hidden="true"
    >
      <rect x="3" y="4" width="18" height="16" rx="2" />
      <circle cx="9" cy="10" r="1.75" />
      <path d="M3 17.5 8.5 12l4 4 3-3 5.5 4.5" />
    </svg>
  );
}

function RemoveIcon() {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.75"
      className="h-3.5 w-3.5"
      aria-hidden="true"
    >
      <path d="M6 6l12 12M18 6L6 18" strokeLinecap="round" />
    </svg>
  );
}

export default function ImageDropzone({
  id,
  label,
  hint,
  value,
  onChange,
  onError,
  tall = false,
}) {
  const inputRef = useRef(null);
  const [dragging, setDragging] = useState(false);
  const [previewUrl, setPreviewUrl] = useState(null);

  useEffect(() => {
    if (!value) {
      setPreviewUrl(null);
      return undefined;
    }
    const url = URL.createObjectURL(value);
    setPreviewUrl(url);
    return () => URL.revokeObjectURL(url);
  }, [value]);

  function acceptFile(file) {
    if (!file) return;
    if (!ACCEPTED_TYPES.includes(file.type)) {
      onError(`${label}: only JPEG, PNG or WebP images are accepted.`);
      return;
    }
    if (file.size > MAX_BYTES) {
      onError(`${label}: image exceeds the 10 MB limit.`);
      return;
    }
    onError("");
    onChange(file);
  }

  function handleDrop(event) {
    event.preventDefault();
    setDragging(false);
    acceptFile(event.dataTransfer.files?.[0]);
  }

  function openPicker() {
    inputRef.current?.click();
  }

  function handleKeyDown(event) {
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      openPicker();
    }
  }

  return (
    <div className="relative">
      <input
        ref={inputRef}
        id={id}
        type="file"
        accept={ACCEPTED_TYPES.join(",")}
        className="sr-only"
        onChange={(event) => {
          acceptFile(event.target.files?.[0]);
          event.target.value = "";
        }}
      />

      <div
        role="button"
        tabIndex={0}
        aria-label={`Upload ${label}`}
        onClick={openPicker}
        onKeyDown={handleKeyDown}
        onDragOver={(event) => {
          event.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={handleDrop}
        className={[
          "group relative cursor-pointer overflow-hidden rounded-lg border transition-colors duration-200",
          tall ? "aspect-[16/6]" : "aspect-[16/10] sm:aspect-[4/3]",
          value
            ? "border-line bg-panel"
            : "border-dashed border-line/90 bg-panel/60 hover:border-amber/50 hover:bg-panel",
          dragging ? "border-amber bg-amber/[0.06]" : "",
        ].join(" ")}
      >
        {previewUrl ? (
          <>
            <img
              src={previewUrl}
              alt={`${label} preview`}
              className="absolute inset-0 h-full w-full object-cover"
            />
            <div className="absolute inset-0 bg-gradient-to-t from-ink/90 via-ink/10 to-ink/30" />

            <div className="absolute inset-x-0 bottom-0 flex items-end justify-between gap-3 p-3.5">
              <div className="min-w-0">
                <p className="truncate text-[13px] font-medium text-ivory">
                  {value.name}
                </p>
                <p className="font-mono text-[10px] uppercase tracking-[0.16em] text-ivory/50">
                  {formatBytes(value.size)} · ready
                </p>
              </div>
              <button
                type="button"
                onClick={(event) => {
                  event.stopPropagation();
                  onChange(null);
                  onError("");
                }}
                className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full border border-ivory/20 bg-ink/60 text-ivory/70 backdrop-blur transition hover:border-ember/60 hover:text-ember"
                aria-label={`Remove ${label}`}
              >
                <RemoveIcon />
              </button>
            </div>

            <span className="absolute right-3 top-3 rounded-full border border-ivory/15 bg-ink/60 px-2 py-0.5 font-mono text-[9px] uppercase tracking-[0.18em] text-ivory/60 opacity-0 backdrop-blur transition group-hover:opacity-100">
              Replace
            </span>
          </>
        ) : (
          <div
            className={[
              "flex h-full flex-col items-center justify-center gap-2 px-5 text-center",
              tall ? "py-8" : "",
            ].join(" ")}
          >
            <span
              className={[
                "mb-1 flex h-10 w-10 items-center justify-center rounded-full border border-line text-muted transition-colors",
                dragging ? "border-amber/60 text-amber" : "group-hover:text-ivory",
              ].join(" ")}
            >
              <ImageIcon />
            </span>
            <p className="text-[13px] font-medium text-ivory/90">{label}</p>
            <p className="text-[11px] leading-relaxed text-muted">
              {hint ?? "Drop image or click to browse"}
            </p>
            <p className="font-mono text-[9px] uppercase tracking-[0.18em] text-muted/60">
              JPEG · PNG · WebP — 10 MB
            </p>
          </div>
        )}
      </div>
    </div>
  );
}
