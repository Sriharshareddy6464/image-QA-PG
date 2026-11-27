import { useEffect, useRef, useState } from "react";
import CorrectedPrompt from "../components/CorrectedPrompt";
import OutputUploader from "../components/OutputUploader";
import PromptInput from "../components/PromptInput";
import QAReport from "../components/QAReport";
import ReferenceUploader from "../components/ReferenceUploader";
import { analyzeProduction, checkHealth } from "../services/qaApi";

const MIN_PROMPT_CHARS = 10;

function StepHeading({ step, title, note }) {
  return (
    <div className="step-heading mb-4">
      <span className="shrink-0 whitespace-nowrap font-mono text-[10px] uppercase tracking-[0.22em] text-amber">
        Step {step}
      </span>
      <h2 className="whitespace-nowrap text-[11px] uppercase tracking-[0.18em] text-ivory/85">
        {title}
      </h2>
      {note ? (
        <span className="hidden shrink-0 font-mono text-[9px] uppercase tracking-[0.16em] text-muted sm:inline">
          {note}
        </span>
      ) : null}
    </div>
  );
}

function StatusChip({ ok, label }) {
  return (
    <span
      className={[
        "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 font-mono text-[9px] uppercase tracking-[0.16em]",
        ok ? "border-sage/30 text-sage" : "border-line text-muted",
      ].join(" ")}
    >
      <span
        className={[
          "h-1 w-1 rounded-full",
          ok ? "bg-sage" : "bg-muted/50",
        ].join(" ")}
      />
      {label}
    </span>
  );
}

function ArrowIcon() {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.5"
      className="h-4 w-4"
      aria-hidden="true"
    >
      <path d="M5 12h14M13 6l6 6-6 6" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

function Spinner() {
  return (
    <svg viewBox="0 0 24 24" className="h-4 w-4 animate-spin" aria-hidden="true">
      <circle cx="12" cy="12" r="9" stroke="currentColor" strokeWidth="2.5" opacity="0.25" fill="none" />
      <path d="M21 12a9 9 0 0 0-9-9" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" fill="none" />
    </svg>
  );
}

function FrameMark() {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.5"
      className="h-[18px] w-[18px] text-amber"
      aria-hidden="true"
    >
      <rect x="3" y="3" width="18" height="18" rx="2.5" />
      <path d="M3 9h18M9 9v12" opacity="0.55" />
    </svg>
  );
}

export default function Studio() {
  const [references, setReferences] = useState({
    characterReference: null,
    environmentReference: null,
    mastershotReference: null,
  });
  const [generatedImage, setGeneratedImage] = useState(null);
  const [prompt, setPrompt] = useState("");
  const [error, setError] = useState("");
  const [result, setResult] = useState(null);
  const [loading, setLoading] = useState(false);
  const [api, setApi] = useState({ online: null, aiConfigured: false });
  const resultRef = useRef(null);

  useEffect(() => {
    let active = true;
    checkHealth().then((status) => {
      if (active) setApi(status);
    });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (result) resultRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [result]);

  const referenceCount = Object.values(references).filter(Boolean).length;
  const promptReady = prompt.trim().length >= MIN_PROMPT_CHARS;
  const outputReady = Boolean(generatedImage);
  const allReady = referenceCount === 3 && promptReady && outputReady;

  function handleReferenceChange(key, file) {
    setReferences((current) => ({ ...current, [key]: file }));
    setResult(null);
  }

  function handleOutputChange(file) {
    setGeneratedImage(file);
    setResult(null);
  }

  async function handleSubmit(event) {
    event.preventDefault();
    if (!allReady || loading) return;

    setLoading(true);
    setError("");
    setResult(null);
    try {
      const data = await analyzeProduction({
        characterReference: references.characterReference,
        environmentReference: references.environmentReference,
        mastershotReference: references.mastershotReference,
        generatedImage,
        originalPrompt: prompt,
      });
      setResult(data);
      setApi((current) => ({ ...current, online: true }));
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  const apiLabel =
    api.online === null
      ? "Checking API"
      : !api.online
        ? "API offline"
        : api.aiConfigured
          ? "API online"
          : "API online · key missing";
  const apiDot =
    api.online === null
      ? "bg-muted/40"
      : !api.online
        ? "bg-ember"
        : api.aiConfigured
          ? "bg-sage"
          : "bg-amber";

  return (
    <div className="min-h-screen">
      <header className="border-b border-line/70">
        <div className="mx-auto flex max-w-5xl items-center justify-between px-6 py-4">
          <div className="flex items-center gap-2.5">
            <FrameMark />
            <span className="whitespace-nowrap text-[13px] font-semibold tracking-[0.08em]">
              IMG QA
            </span>
            <span className="hidden text-line sm:inline">/</span>
            <span className="hidden whitespace-nowrap font-mono text-[10px] uppercase tracking-[0.18em] text-muted sm:inline">
              Image Query Assistant
            </span>
          </div>
          <div className="flex items-center gap-2 whitespace-nowrap font-mono text-[9px] uppercase tracking-[0.16em] text-muted">
            <span className={["h-1.5 w-1.5 rounded-full", apiDot].join(" ")} />
            {apiLabel}
            <span className="ml-3 hidden text-muted/50 sm:inline">Studio · v0.2</span>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-5xl px-6 pb-24 pt-14">
        <section className="mb-14">
          <p className="eyebrow mb-4">Production QA · New analysis</p>
          <h1 className="max-w-2xl font-display text-[40px] leading-[1.08] tracking-[-0.01em] text-ivory sm:text-[52px]">
            Every frame, held to <em className="text-amber-soft">the brief.</em>
          </h1>
          <p className="mt-4 max-w-xl text-[13.5px] leading-relaxed text-muted">
            Compare a generated production image against its character, environment and
            mastershot references. IMG QA reports what drifted and rewrites the prompt to
            fix it.
          </p>
        </section>

        <form onSubmit={handleSubmit} className="space-y-12">
          <section>
            <StepHeading step="01" title="Production references" note="All required" />
            <ReferenceUploader
              values={references}
              onChange={handleReferenceChange}
              onError={setError}
            />
          </section>

          <section>
            <StepHeading step="02" title="Original generation prompt" note="Required" />
            <PromptInput
              value={prompt}
              onChange={(value) => {
                setPrompt(value);
                setResult(null);
              }}
            />
          </section>

          <section>
            <StepHeading step="03" title="Generated output" note="Required" />
            <OutputUploader
              value={generatedImage}
              onChange={handleOutputChange}
              onError={setError}
            />
          </section>

          <section className="border-t border-line/70 pt-6">
            {error ? (
              <div
                role="alert"
                className="mb-5 flex items-start gap-2.5 rounded-lg border border-ember/35 bg-ember/[0.07] px-4 py-3 text-[12.5px] leading-relaxed text-ember"
              >
                <span className="mt-1.5 inline-block h-1.5 w-1.5 shrink-0 rounded-full bg-ember" />
                {error}
              </div>
            ) : null}

            <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
              <div className="flex flex-wrap items-center gap-2">
                <StatusChip ok={referenceCount === 3} label={`References ${referenceCount}/3`} />
                <StatusChip ok={promptReady} label="Prompt" />
                <StatusChip ok={outputReady} label="Output" />
              </div>

              <button
                type="submit"
                disabled={!allReady || loading}
                className="inline-flex items-center justify-center gap-2.5 rounded-lg bg-amber px-6 py-3 text-[13px] font-semibold tracking-wide text-ink transition hover:bg-amber-soft disabled:cursor-not-allowed disabled:bg-line disabled:text-muted"
              >
                {loading ? (
                  <>
                    <Spinner />
                    Sending inputs…
                  </>
                ) : (
                  <>
                    Analyze production image
                    <ArrowIcon />
                  </>
                )}
              </button>
            </div>
            <p className="mt-3 text-right font-mono text-[9px] uppercase tracking-[0.16em] text-muted/60">
              {loading
                ? "Extracting requirements · evaluating output"
                : "Evaluates and corrects · never generates or edits images"}
            </p>
          </section>
        </form>

        {result ? (
          <div ref={resultRef} className="mt-12 scroll-mt-8 space-y-6">
            <QAReport report={result} />
            <CorrectedPrompt prompt={result.corrected_prompt} />
          </div>
        ) : null}
      </main>

      <footer className="border-t border-line/70">
        <div className="mx-auto flex max-w-5xl flex-wrap items-center justify-between gap-2 px-6 py-5 font-mono text-[9px] uppercase tracking-[0.16em] text-muted/60">
          <span>IMG QA · Production analysis pipeline</span>
          <span>Two-stage Gemini QA · v0.2</span>
        </div>
      </footer>
    </div>
  );
}
