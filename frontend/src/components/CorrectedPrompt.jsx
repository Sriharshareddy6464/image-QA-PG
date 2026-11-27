import { useEffect, useRef, useState } from "react";

function CopyIcon() {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.5"
      className="h-3.5 w-3.5"
      aria-hidden="true"
    >
      <rect x="9" y="9" width="11" height="11" rx="2" />
      <path d="M5 15V5.5A1.5 1.5 0 0 1 6.5 4H15" strokeLinecap="round" />
    </svg>
  );
}

function CheckIcon() {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.75"
      className="h-3.5 w-3.5"
      aria-hidden="true"
    >
      <path d="M5 12.5l4.5 4.5L19 7.5" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

function fallbackCopy(text) {
  const textarea = document.createElement("textarea");
  textarea.value = text;
  textarea.style.position = "fixed";
  textarea.style.opacity = "0";
  document.body.appendChild(textarea);
  textarea.select();
  document.execCommand("copy");
  textarea.remove();
}

export default function CorrectedPrompt({ prompt }) {
  const [copied, setCopied] = useState(false);
  const timeoutRef = useRef(null);

  useEffect(() => () => clearTimeout(timeoutRef.current), []);

  async function handleCopy() {
    try {
      await navigator.clipboard.writeText(prompt);
    } catch {
      fallbackCopy(prompt);
    }
    setCopied(true);
    clearTimeout(timeoutRef.current);
    timeoutRef.current = setTimeout(() => setCopied(false), 2000);
  }

  return (
    <section className="animate-[fadeup_400ms_ease-out] rounded-xl border border-line bg-panel">
      <header className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-6 py-4">
        <p className="eyebrow">Corrected generation prompt</p>
        <button
          type="button"
          onClick={handleCopy}
          className={[
            "inline-flex items-center gap-2 rounded-lg border px-3.5 py-2 font-mono text-[10px] uppercase tracking-[0.16em] transition",
            copied
              ? "border-sage/50 text-sage"
              : "border-amber/50 text-amber hover:border-amber hover:bg-amber/10",
          ].join(" ")}
        >
          {copied ? <CheckIcon /> : <CopyIcon />}
          {copied ? "Copied" : "Copy prompt"}
        </button>
      </header>
      <div className="px-6 py-6">
        <blockquote className="whitespace-pre-wrap border-l-2 border-amber/60 pl-4 text-[13.5px] leading-relaxed text-ivory/85">
          {prompt}
        </blockquote>
        <p className="mt-5 flex items-center gap-2 font-mono text-[9px] uppercase tracking-[0.16em] text-muted">
          <span className="flex h-4 w-4 items-center justify-center rounded-full border border-sage/40 text-sage">
            <CheckIcon />
          </span>
          Ready for another generation attempt
        </p>
      </div>
    </section>
  );
}
