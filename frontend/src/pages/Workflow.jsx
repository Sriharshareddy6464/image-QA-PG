import SiteHeader from "../components/SiteHeader";
import { RESOURCE_ACTIONS, SHEET_FORMATS, WORKFLOW_STAGES } from "../data/workflow";
import { navigate, ROUTES } from "../router";

function ExternalIcon() {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.5"
      className="h-3 w-3"
      aria-hidden="true"
    >
      <path d="M8 16 16 8M9.5 8H16v6.5" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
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

function ResourceCard({ resource }) {
  return (
    <a
      href={resource.url}
      target="_blank"
      rel="noopener noreferrer"
      className="group flex flex-col justify-between gap-4 rounded-lg border border-line bg-panel px-4 py-3.5 transition hover:border-amber/50 hover:bg-raised/60"
    >
      <div className="flex items-start justify-between gap-3">
        <p className="text-[13px] font-medium leading-snug text-ivory">{resource.title}</p>
        <span className="shrink-0 rounded-full border border-line px-2 py-0.5 font-mono text-[9px] uppercase tracking-[0.14em] text-muted">
          {resource.type}
        </span>
      </div>
      <span className="inline-flex items-center gap-1.5 font-mono text-[9px] uppercase tracking-[0.16em] text-amber/90 transition group-hover:text-amber">
        {RESOURCE_ACTIONS[resource.type]}
        <ExternalIcon />
      </span>
    </a>
  );
}

function StageSection({ stage, title, purpose, resources, grid = false }) {
  return (
    <section aria-labelledby={`stage-${stage.toLowerCase().replace(/\s+/g, "-")}`}>
      <div className="mb-4 flex flex-wrap items-baseline gap-x-4 gap-y-1 border-b border-line/70 pb-3">
        <span className="font-mono text-[10px] uppercase tracking-[0.22em] text-amber">
          {stage}
        </span>
        <h2
          id={`stage-${stage.toLowerCase().replace(/\s+/g, "-")}`}
          className="font-display text-[24px] leading-tight text-ivory"
        >
          {title}
        </h2>
      </div>
      <p className="mb-4 max-w-2xl text-[12.5px] leading-relaxed text-muted">{purpose}</p>
      <div
        className={[
          "grid gap-2.5",
          grid ? "sm:grid-cols-2 lg:grid-cols-3" : "sm:grid-cols-2",
        ].join(" ")}
      >
        {resources.map((resource) => (
          <ResourceCard key={resource.url} resource={resource} />
        ))}
      </div>
    </section>
  );
}

export default function Workflow() {
  return (
    <div className="min-h-screen">
      <SiteHeader />

      <main className="mx-auto max-w-6xl px-6 pb-24 pt-12">
        <section className="mb-12">
          <p className="eyebrow mb-4">Production workflow · AI-assisted video creation</p>
          <h1 className="max-w-2xl font-display text-[40px] leading-[1.08] tracking-[-0.01em] text-ivory sm:text-[52px]">
            Production <em className="text-amber-soft">Workflow</em>
          </h1>
          <p className="mt-4 max-w-xl text-[13.5px] leading-relaxed text-muted">
            Follow the team's AI-assisted production process. Open the tools, forms,
            datasets, and templates required at each stage.
          </p>
        </section>

        <div className="space-y-12">
          {WORKFLOW_STAGES.map((stage) => (
            <StageSection
              key={stage.id}
              stage={stage.stage}
              title={stage.title}
              purpose={stage.purpose}
              resources={stage.resources}
              grid={stage.resources.length > 2}
            />
          ))}

          <StageSection
            stage="Reference"
            title="Sheet Formats"
            purpose="Give users quick access to the team's spreadsheet formats."
            resources={SHEET_FORMATS}
          />

          <section className="rounded-xl border border-amber/25 bg-panel px-6 py-7 sm:px-8">
            <p className="eyebrow mb-2">Final action</p>
            <h2 className="font-display text-[30px] leading-tight text-ivory">
              Review your production output
            </h2>
            <p className="mt-2 max-w-xl text-[13px] leading-relaxed text-muted">
              Review your production references and generated images, ask visual QA
              questions, compare shots, and request a QA report or corrected prompt.
            </p>
            <button
              type="button"
              onClick={() => navigate(ROUTES.studio)}
              className="mt-5 inline-flex items-center gap-2.5 rounded-lg bg-amber px-6 py-3 text-[13px] font-semibold tracking-wide text-ink transition hover:bg-amber-soft"
            >
              Open Conversation Studio
              <ArrowIcon />
            </button>
          </section>
        </div>
      </main>

      <footer className="border-t border-line/70">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-2 px-6 py-5 font-mono text-[9px] uppercase tracking-[0.16em] text-muted/60">
          <span>IMG QA · Production workflow</span>
          <span>Gemini Gems · n8n · Sheets · v0.4</span>
        </div>
      </footer>
    </div>
  );
}
