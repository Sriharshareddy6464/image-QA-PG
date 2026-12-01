import { useEffect, useMemo, useState } from "react";
import SiteHeader from "../components/SiteHeader";
import { getProject, projectFileUrl } from "../services/projectApi";
import { PROJECT_CATEGORIES } from "../data/projectFiles";
import { navigate, projectStudioRoute, ROUTES } from "../router";
const STATUS_STYLE = {
  ready: "border-sage/40 text-sage",
  failed: "border-ember/50 text-ember",
  unsupported: "border-amber/50 text-amber",
};

const CATEGORY_LABELS = new Map(
  PROJECT_CATEGORIES.map((category) => [category.id, category.label]),
);

function formatMoment(iso) {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "Unknown";
  return date.toLocaleString([], {
    month: "short",
    day: "numeric",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function formatBytes(bytes) {
  if (!Number.isFinite(bytes)) return "";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function ArrowLeftIcon() {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.5"
      className="h-4 w-4"
      aria-hidden="true"
    >
      <path d="M19 12H5M11 6l-6 6 6 6" strokeLinecap="round" strokeLinejoin="round" />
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

function Stat({ label, value, accent = "text-ivory" }) {
  return (
    <div className="rounded-lg border border-line/70 bg-ink/40 px-4 py-3">
      <p className="font-mono text-[9px] uppercase tracking-[0.14em] text-muted/70">{label}</p>
      <p className={["mt-1 font-mono text-[20px] tabular-nums", accent].join(" ")}>{value}</p>
    </div>
  );
}

function StatusChip({ status }) {
  return (
    <span
      className={[
        "rounded-full border px-2 py-0.5 font-mono text-[8.5px] uppercase tracking-[0.14em]",
        STATUS_STYLE[status] ?? "border-line text-muted",
      ].join(" ")}
    >
      {status}
    </span>
  );
}

function FileRow({ projectId, file }) {
  return (
    <div className="rounded-lg border border-line bg-panel px-3 py-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="min-w-0 truncate text-[12.5px] font-medium text-ivory">
          {file.original_filename}
        </p>
        <StatusChip status={file.processing_status} />
      </div>
      <p className="mt-1 font-mono text-[8.5px] uppercase tracking-[0.12em] text-muted/60">
        {file.mime_type} · {formatBytes(file.size_bytes)} ·{" "}
        {file.extracted_chars.toLocaleString()} chars · {formatMoment(file.uploaded_at)}
      </p>
      {file.error ? (
        <p className="mt-2 rounded-md border border-ember/30 bg-ember/[0.06] px-2.5 py-1.5 text-[11px] leading-relaxed text-ember">
          {file.error}
        </p>
      ) : null}
      <a
        href={projectFileUrl(projectId, file.id)}
        target="_blank"
        rel="noopener noreferrer"
        className="mt-2 inline-block font-mono text-[8.5px] uppercase tracking-[0.14em] text-amber/80 transition hover:text-amber"
      >
        Download original ↗
      </a>
    </div>
  );
}

export default function ProjectDetail({ projectId }) {
  const [project, setProject] = useState(null);
  const [status, setStatus] = useState("loading");
  const [error, setError] = useState("");

  async function load() {
    setStatus("loading");
    setError("");
    try {
      const data = await getProject(projectId);
      setProject(data);
      setStatus("ready");
    } catch (err) {
      setError(err.message);
      setStatus(err.status === 404 ? "notfound" : "error");
    }
  }

  useEffect(() => {
    load();
  }, [projectId]);

  const grouped = useMemo(() => {
    const files = project?.files ?? [];
    return PROJECT_CATEGORIES.map((category) => ({
      ...category,
      files: files.filter((file) => file.category === category.id),
    }));
  }, [project]);

  if (status === "loading") {
    return (
      <div className="min-h-screen">
        <SiteHeader />
        <main className="mx-auto flex min-h-[60vh] max-w-6xl items-center justify-center px-6">
          <div className="flex items-center gap-3 text-muted">
            <span className="h-4 w-4 animate-spin rounded-full border-2 border-muted/30 border-t-ember" />
            <span className="font-mono text-[10px] uppercase tracking-[0.18em]">
              Loading project…
            </span>
          </div>
        </main>
      </div>
    );
  }

  if (status === "notfound" || status === "error") {
    return (
      <div className="min-h-screen">
        <SiteHeader />
        <main className="mx-auto flex min-h-[60vh] max-w-6xl items-center justify-center px-6">
          <div className="max-w-md rounded-xl border border-line bg-panel/70 px-6 py-8 text-center">
            <p className="eyebrow mb-3">{status === "notfound" ? "404" : "API error"}</p>
            <h1 className="font-display text-[28px] text-ivory">
              {status === "notfound" ? "Project not found" : "Could not load this project"}
            </h1>
            <p className="mt-2 text-[13px] leading-relaxed text-muted">
              {status === "notfound"
                ? "This project may have been deleted, or the link is out of date."
                : error || "The IMG QA API did not respond."}
            </p>
            <div className="mt-5 flex flex-wrap items-center justify-center gap-2">
              {status === "error" ? (
                <button
                  type="button"
                  onClick={load}
                  className="rounded-lg border border-ember/50 px-4 py-2 font-mono text-[10px] uppercase tracking-[0.16em] text-ember transition hover:bg-ember/10"
                >
                  Retry
                </button>
              ) : null}
              <button
                type="button"
                onClick={() => navigate(ROUTES.dashboard)}
                className="rounded-lg border border-line px-4 py-2 font-mono text-[10px] uppercase tracking-[0.16em] text-muted transition hover:border-amber/50 hover:text-amber"
              >
                Back to Dashboard
              </button>
            </div>
          </div>
        </main>
      </div>
    );
  }

  const readyCount = project.files.filter((file) => file.processing_status === "ready").length;
  const issueCount = project.files.filter(
    (file) => file.processing_status !== "ready",
  ).length;

  return (
    <div className="min-h-screen">
      <SiteHeader />

      <main className="mx-auto max-w-5xl px-6 pb-24 pt-8">
        <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
          <button
            type="button"
            onClick={() => navigate(ROUTES.dashboard)}
            className="inline-flex items-center gap-2 font-mono text-[10px] uppercase tracking-[0.16em] text-muted transition hover:text-amber"
          >
            <ArrowLeftIcon />
            Back to Dashboard
          </button>
          <button
            type="button"
            onClick={() => navigate(projectStudioRoute(project.project_id))}
            className="inline-flex items-center gap-2.5 rounded-lg border border-ember/50 px-5 py-2.5 text-[12.5px] font-semibold tracking-wide text-ember transition hover:bg-ember/10"
          >
            Open Project Studio
            <ArrowIcon />
          </button>
        </div>

        <header className="mb-8">
          <p className="eyebrow mb-3">
            <span className="text-ember">Project Session</span> · {project.project_id} · Created{" "}
            {formatMoment(project.created_at)}
          </p>
          <h1 className="font-display text-[34px] leading-[1.1] text-ivory sm:text-[42px]">
            {project.title}
          </h1>
          <p className="mt-3 font-mono text-[9px] uppercase tracking-[0.14em] text-muted/60">
            Last updated {formatMoment(project.updated_at)}
          </p>
        </header>

        <div className="space-y-12">
          <section aria-labelledby="project-overview" className="scroll-mt-6">
            <div className="mb-4 flex flex-wrap items-baseline justify-between gap-2 border-b border-line/70 pb-3">
              <h2 id="project-overview" className="font-display text-[24px] leading-tight text-ivory">
                Overview
              </h2>
              <span className="font-mono text-[9px] uppercase tracking-[0.14em] text-muted/60">
                Read-only review
              </span>
            </div>
            <div className="grid gap-2.5 sm:grid-cols-4">
              <Stat label="Documents" value={project.files.length} />
              <Stat label="Ready" value={readyCount} accent="text-sage" />
              <Stat
                label="Needs attention"
                value={issueCount}
                accent={issueCount ? "text-ember" : "text-ivory"}
              />
              <Stat label="Messages" value={project.messages.length} />
            </div>
          </section>

          <section aria-labelledby="project-documents" className="scroll-mt-6">
            <div className="mb-4 flex flex-wrap items-baseline justify-between gap-2 border-b border-line/70 pb-3">
              <h2
                id="project-documents"
                className="font-display text-[24px] leading-tight text-ivory"
              >
                Production documents
              </h2>
              <span className="font-mono text-[9px] uppercase tracking-[0.14em] text-muted/60">
                {project.files.length} file{project.files.length === 1 ? "" : "s"} · parsed on upload
              </span>
            </div>
            <div className="space-y-4">
              {grouped.map((category) => (
                <div key={category.id}>
                  <div className="mb-2 flex items-baseline justify-between gap-2">
                    <h3 className="eyebrow">{category.label}</h3>
                    <span className="font-mono text-[9px] uppercase tracking-[0.14em] text-muted/50">
                      {category.files.length} file{category.files.length === 1 ? "" : "s"}
                    </span>
                  </div>
                  {category.files.length ? (
                    <div className="space-y-2">
                      {category.files.map((file) => (
                        <FileRow key={file.id} projectId={project.project_id} file={file} />
                      ))}
                    </div>
                  ) : (
                    <p className="rounded-lg border border-line/50 bg-ink/30 px-3 py-2 text-[11.5px] text-muted/70">
                      No {CATEGORY_LABELS.get(category.id)?.toLowerCase() ?? "file"} uploaded.
                    </p>
                  )}
                </div>
              ))}
            </div>
          </section>

          <section aria-labelledby="project-conversation" className="scroll-mt-6">
            <div className="mb-4 flex flex-wrap items-baseline justify-between gap-2 border-b border-line/70 pb-3">
              <h2
                id="project-conversation"
                className="font-display text-[24px] leading-tight text-ivory"
              >
                Conversation
              </h2>
              <span className="font-mono text-[9px] uppercase tracking-[0.14em] text-muted/60">
                {project.messages.length} message{project.messages.length === 1 ? "" : "s"} · chronological
              </span>
            </div>
            {project.messages.length ? (
              <div className="space-y-4 rounded-xl border border-line/70 bg-panel/40 px-4 py-5 sm:px-6">
                {project.messages.map((message) => (
                  <div
                    key={message.id}
                    className={[
                      "max-w-[85%] rounded-xl border px-4 py-3",
                      message.role === "user"
                        ? "ml-auto border-ember/30 bg-ember/[0.05]"
                        : "border-line bg-panel",
                    ].join(" ")}
                  >
                    <p className="font-mono text-[8.5px] uppercase tracking-[0.14em] text-muted/60">
                      {message.role === "user" ? "You" : "IMG QA"} ·{" "}
                      {formatMoment(message.created_at)}
                    </p>
                    <p className="mt-1.5 whitespace-pre-wrap text-[12.5px] leading-relaxed text-ivory/85">
                      {message.text}
                    </p>
                  </div>
                ))}
              </div>
            ) : (
              <div className="rounded-xl border border-line bg-panel/60 px-5 py-6">
                <p className="text-[13px] leading-relaxed text-muted">
                  No messages yet. Open this project in Project Studio to ask about the documents.
                </p>
              </div>
            )}
          </section>
        </div>
      </main>

      <footer className="border-t border-line/70">
        <div className="mx-auto flex max-w-5xl flex-wrap items-center justify-between gap-2 px-6 py-5 font-mono text-[9px] uppercase tracking-[0.16em] text-muted/60">
          <span>IMG QA · Project review</span>
          <span>Read-only · continue in Project Studio to edit</span>
        </div>
      </footer>
    </div>
  );
}
