import { useRef } from "react";
import { imageUrl } from "../services/sessionApi";

const ACCEPTED = "image/jpeg,image/png,image/webp";

function PlusIcon() {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.75"
      className="h-3.5 w-3.5"
      aria-hidden="true"
    >
      <path d="M12 5v14M5 12h14" strokeLinecap="round" />
    </svg>
  );
}

function SwapIcon() {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.75"
      className="h-3.5 w-3.5"
      aria-hidden="true"
    >
      <path
        d="M7 7h11l-2.5-2.5M17 17H6l2.5 2.5"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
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

export function AddTile({ id, label, onFile, disabled }) {
  const inputRef = useRef(null);

  return (
    <>
      <input
        ref={inputRef}
        id={id}
        type="file"
        accept={ACCEPTED}
        className="sr-only"
        onChange={(event) => {
          const file = event.target.files?.[0];
          event.target.value = "";
          if (file) onFile(file);
        }}
      />
      <button
        type="button"
        disabled={disabled}
        onClick={() => inputRef.current?.click()}
        className="flex w-full items-center justify-center gap-2 rounded-lg border border-dashed border-line bg-panel/50 px-3 py-3 text-[11.5px] text-muted transition hover:border-amber/50 hover:text-ivory disabled:cursor-not-allowed disabled:opacity-50"
      >
        <PlusIcon />
        Add {label}
      </button>
    </>
  );
}

export function AssetTile({ sessionId, asset, label, disabled, onRemove, onReplace }) {
  const inputRef = useRef(null);

  return (
    <figure className="overflow-hidden rounded-lg border border-line bg-panel">
      <input
        ref={inputRef}
        type="file"
        accept={ACCEPTED}
        className="sr-only"
        onChange={(event) => {
          const file = event.target.files?.[0];
          event.target.value = "";
          if (file) onReplace(file);
        }}
      />
      <img
        src={imageUrl(sessionId, asset.id)}
        alt={`${label} — ${asset.filename}`}
        loading="lazy"
        className="aspect-[4/3] w-full bg-raised object-cover"
      />
      <figcaption className="flex items-center justify-between gap-2 px-2.5 py-2">
        <div className="min-w-0">
          <p className="truncate text-[11px] font-medium text-ivory">{label}</p>
          <p className="truncate font-mono text-[9px] uppercase tracking-[0.14em] text-muted/70">
            {asset.filename}
          </p>
        </div>
        <div className="flex shrink-0 items-center gap-1">
          <button
            type="button"
            disabled={disabled}
            onClick={() => inputRef.current?.click()}
            className="flex h-6 w-6 items-center justify-center rounded border border-line text-muted transition hover:border-amber/50 hover:text-amber disabled:cursor-not-allowed disabled:opacity-50"
            aria-label={`Replace ${label}`}
          >
            <SwapIcon />
          </button>
          <button
            type="button"
            disabled={disabled}
            onClick={onRemove}
            className="flex h-6 w-6 items-center justify-center rounded border border-line text-muted transition hover:border-ember/60 hover:text-ember disabled:cursor-not-allowed disabled:opacity-50"
            aria-label={`Remove ${label}`}
          >
            <RemoveIcon />
          </button>
        </div>
      </figcaption>
    </figure>
  );
}
