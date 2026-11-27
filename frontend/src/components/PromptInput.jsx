const MIN_CHARS = 10;
const MAX_CHARS = 8000;

export default function PromptInput({ value, onChange }) {
  const count = value.length;
  const tooShort = count > 0 && value.trim().length < MIN_CHARS;

  return (
    <div className="overflow-hidden rounded-lg border border-line bg-panel/60 transition-colors focus-within:border-amber/50">
      <textarea
        id="original-prompt"
        value={value}
        onChange={(event) => onChange(event.target.value)}
        maxLength={MAX_CHARS}
        rows={6}
        spellCheck={false}
        placeholder={
          "A girl standing beside her bed, wearing her cream-colored outfit, looking towards the bedroom door. Medium-wide cinematic shot, warm morning lighting..."
        }
        className="block w-full resize-y bg-transparent px-4 py-4 text-[13.5px] leading-relaxed text-ivory placeholder:text-muted/55 focus:outline-none"
        aria-describedby="prompt-meta"
      />
      <div
        id="prompt-meta"
        className="flex items-center justify-between border-t border-line/70 px-4 py-2.5"
      >
        <p className="font-mono text-[9px] uppercase tracking-[0.18em] text-muted/70">
          Original generation prompt
        </p>
        <p
          className={[
            "font-mono text-[10px] tabular-nums",
            tooShort ? "text-ember" : "text-muted",
          ].join(" ")}
        >
          {count.toLocaleString()} / {MAX_CHARS.toLocaleString()}
        </p>
      </div>
    </div>
  );
}
