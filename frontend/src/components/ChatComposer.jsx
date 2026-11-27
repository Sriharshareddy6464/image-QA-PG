import { useRef } from "react";

const ACCEPTED = "image/jpeg,image/png,image/webp";

function AttachIcon() {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.5"
      className="h-4 w-4"
      aria-hidden="true"
    >
      <path
        d="M20 11.5l-7.4 7.4a5 5 0 0 1-7.1-7.1l7.4-7.4a3.4 3.4 0 0 1 4.8 4.8l-7.4 7.4a1.8 1.8 0 0 1-2.5-2.5l6.9-6.9"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

function SendIcon() {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.75"
      className="h-4 w-4"
      aria-hidden="true"
    >
      <path d="M4 12h15M13 5.5 19.5 12 13 18.5" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

export default function ChatComposer({
  value,
  onChange,
  onSend,
  onAttach,
  onDetach,
  attachments,
  busy,
  disabled,
  needsPrompt,
  attaching,
}) {
  const inputRef = useRef(null);
  const canSend = Boolean(value.trim()) && !busy && !disabled;

  function handleKeyDown(event) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      if (canSend) onSend();
    }
  }

  return (
    <div className="sticky bottom-0 -mx-1 bg-ink/95 px-1 pb-4 pt-3 backdrop-blur">
      {attachments.length ? (
        <div className="mb-2 flex flex-wrap gap-1.5">
          {attachments.map((asset) => (
            <span
              key={asset.id}
              className="inline-flex items-center gap-1.5 rounded-full border border-line bg-panel px-2.5 py-1 font-mono text-[9px] uppercase tracking-[0.14em] text-muted"
            >
              {asset.filename}
              <button
                type="button"
                onClick={() => onDetach(asset.id)}
                className="text-muted transition hover:text-ember"
                aria-label={`Remove attachment ${asset.filename}`}
              >
                ×
              </button>
            </span>
          ))}
        </div>
      ) : null}

      <div className="overflow-hidden rounded-xl border border-line bg-panel transition-colors focus-within:border-amber/50">
        <textarea
          value={value}
          onChange={(event) => onChange(event.target.value)}
          onKeyDown={handleKeyDown}
          rows={2}
          maxLength={4000}
          spellCheck={false}
          placeholder={
            needsPrompt
              ? "Save an original prompt in the context panel to start the conversation…"
              : "Ask about character consistency, environment, framing, or ask for a QA report…"
          }
          className="block w-full resize-none bg-transparent px-4 py-3 text-[13px] leading-relaxed text-ivory placeholder:text-muted/55 focus:outline-none"
        />
        <div className="flex items-center justify-between border-t border-line/70 px-3 py-2">
          <div className="flex items-center gap-2">
            <input
              ref={inputRef}
              type="file"
              accept={ACCEPTED}
              className="sr-only"
              onChange={(event) => {
                const file = event.target.files?.[0];
                event.target.value = "";
                if (file) onAttach(file);
              }}
            />
            <button
              type="button"
              disabled={disabled || busy || attaching}
              onClick={() => inputRef.current?.click()}
              className="inline-flex items-center gap-1.5 rounded-lg border border-line px-2.5 py-1.5 font-mono text-[9px] uppercase tracking-[0.14em] text-muted transition hover:border-amber/50 hover:text-amber disabled:cursor-not-allowed disabled:opacity-50"
            >
              <AttachIcon />
              {attaching ? "Uploading…" : "Attach"}
            </button>
            <span className="hidden font-mono text-[9px] uppercase tracking-[0.14em] text-muted/50 sm:inline">
              Enter to send · Shift+Enter newline
            </span>
          </div>
          <button
            type="button"
            disabled={!canSend}
            onClick={onSend}
            className="inline-flex items-center gap-2 rounded-lg bg-amber px-4 py-2 text-[12px] font-semibold text-ink transition hover:bg-amber-soft disabled:cursor-not-allowed disabled:bg-line disabled:text-muted"
          >
            {busy ? "Analyzing…" : "Send"}
            {busy ? null : <SendIcon />}
          </button>
        </div>
      </div>
    </div>
  );
}
