import { useEffect, useRef, useState } from "react";
import NewSessionControl from "../components/NewSessionControl";
import SiteHeader from "../components/SiteHeader";
import { PROJECT_CATEGORIES } from "../data/projectFiles";
import {
  getProject,
  projectFileUrl,
  removeProjectFile,
  sendProjectMessage,
  uploadProjectFile,
} from "../services/projectApi";
import { navigate, ROUTES } from "../router";

const MAX_BYTES = 25 * 1024 * 1024;

const EXAMPLES = [
  "What happens in scene S01?",
  "Which characters appear in the shot division?",
  "What is the mastershot prompt for S01?",
  "Do the screenplay and shot division agree?",
];

const STATUS_STYLE = {
  ready: "border-sage/40 text-sage",
  failed: "border-ember/45 text-ember",
  unsupported: "border-amber/40 text-amber",
};

function Spinner({ className = "h-4 w-4" }) {
  return (
    <svg viewBox="0 0 24 24" className={`${className} animate-spin`} aria-hidden="true">
      <circle cx="12" cy="12" r="9" stroke="currentColor" strokeWidth="2.5" opacity="0.25" fill="none" />
      <path d="M21 12a9 9 0 0 0-9-9" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" fill="none" />
    </svg>
  );
}

function ErrorBanner({ message, onDismiss }) {
  if (!message) return null;
  return (
    <div
      role="alert"
      className="mb-3 flex items-start justify-between gap-3 rounded-lg border border-ember/35 bg-ember/[0.07] px-4 py-3 text-[12.5px] leading-relaxed text-ember"
    >
      <span className="flex items-start gap-2.5">
        <span className="mt-1.5 inline-block h-1.5 w-1.5 shrink-0 rounded-full bg-ember" />
        {message}
      </span>
      <button
        type="button"
        onClick={onDismiss}
        className="shrink-0 font-mono text-[10px] uppercase tracking-[0.14em] text-ember/70 transition hover:text-ember"
      >
        Dismiss
      </button>
    </div>
  );
}

function formatStamp(iso) {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleString([], {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function formatSize(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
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

function metaLine(file) {
  const meta = file.document_meta;
  if (!meta) return null;
  if (Array.isArray(meta.sheets)) {
    const names = meta.sheets.map((sheet) => sheet.name).join(", ");
    return `${meta.sheets.length} sheet(s): ${names}`;
  }
  if (meta.row_count !== undefined) return `${meta.row_count} row(s)`;
  if (meta.pages !== undefined) return `${meta.pages} page(s)`;
  return null;
}

function CategoryCard({ projectId, category, file, uploading, onUpload, onRemove }) {
  const inputRef = useRef(null);

  function pick(event) {
    const picked = event.target.files?.[0];
    event.target.value = "";
    if (picked) onUpload(category.id, picked, file?.id);
  }

  return (
    <div className="rounded-xl border border-line bg-panel/70 p-3.5">
      <div className="flex items-start justify-between gap-2">
        <p className="font-mono text-[9.5px] uppercase tracking-[0.14em] text-ivory/85">
          {category.label}
        </p>
        {file ? <StatusChip status={file.processing_status} /> : null}
      </div>
      <p className="mt-1 text-[11px] leading-relaxed text-muted/80">{category.description}</p>

      {file ? (
        <div className="mt-2.5">
          <p className="truncate text-[12px] text-ivory" title={file.original_filename}>
            {file.original_filename}
          </p>
          <p className="mt-0.5 font-mono text-[9px] uppercase tracking-[0.12em] text-muted/60">
            {formatSize(file.size_bytes)} · {file.extracted_chars.toLocaleString()} chars
            {metaLine(file) ? ` · ${metaLine(file)}` : ""}
          </p>
          {file.error ? (
            <p className="mt-1 text-[11px] leading-relaxed text-ember/90">{file.error}</p>
          ) : null}
          <div className="mt-2 flex flex-wrap items-center gap-1.5">
            <a
              href={projectFileUrl(projectId, file.id)}
              target="_blank"
              rel="noopener noreferrer"
              className="rounded-md border border-line px-2 py-1 font-mono text-[8.5px] uppercase tracking-[0.14em] text-muted transition hover:border-amber/50 hover:text-amber"
            >
              Download
            </a>
            <button
              type="button"
              onClick={() => inputRef.current?.click()}
              disabled={uploading}
              className="rounded-md border border-line px-2 py-1 font-mono text-[8.5px] uppercase tracking-[0.14em] text-muted transition hover:border-amber/50 hover:text-amber disabled:opacity-50"
            >
              {uploading ? "Processing…" : "Replace"}
            </button>
            <button
              type="button"
              onClick={() => onRemove(file)}
              disabled={uploading}
              className="rounded-md border border-line px-2 py-1 font-mono text-[8.5px] uppercase tracking-[0.14em] text-muted transition hover:border-ember/50 hover:text-ember disabled:opacity-50"
            >
              Remove
            </button>
          </div>
        </div>
      ) : (
        <button
          type="button"
          onClick={() => inputRef.current?.click()}
          disabled={uploading}
          className="mt-2.5 inline-flex items-center gap-2 rounded-md border border-dashed border-line px-2.5 py-1.5 font-mono text-[8.5px] uppercase tracking-[0.14em] text-muted transition hover:border-amber/50 hover:text-amber disabled:cursor-not-allowed disabled:opacity-50"
        >
          {uploading ? <Spinner className="h-3 w-3" /> : null}
          {uploading ? "Processing…" : `Upload ${category.extensions.join(" ")}`}
        </button>
      )}

      <input
        ref={inputRef}
        type="file"
        accept={category.extensions.join(",")}
        onChange={pick}
        className="hidden"
        aria-label={`Upload ${category.label}`}
      />
    </div>
  );
}

export default function ProjectStudio({ projectId, embedded = false }) {
  const [project, setProject] = useState(null);
  const [booting, setBooting] = useState(true);
  const [bootError, setBootError] = useState("");
  const [attempt, setAttempt] = useState(0);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [uploading, setUploading] = useState(null);
  const [draft, setDraft] = useState("");
  const endRef = useRef(null);

  useEffect(() => {
    let active = true;
    setBooting(true);
    setBootError("");
    getProject(projectId)
      .then((loaded) => {
        if (active) setProject(loaded);
      })
      .catch((err) => {
        if (!active) return;
        setBootError(
          err.status === 404
            ? "This project could not be found. It may have been deleted — open the Dashboard to pick another project."
            : err.message,
        );
      })
      .finally(() => {
        if (active) setBooting(false);
      });
    return () => {
      active = false;
    };
  }, [projectId, attempt]);

  const messages = project?.messages ?? [];

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages.length, busy]);

  function filesFor(categoryId) {
    return project?.files.find((file) => file.category === categoryId) ?? null;
  }

  async function handleUpload(category, file, replaces) {
    if (file.size > MAX_BYTES) {
      setError("Document exceeds the 25 MB limit.");
      return;
    }
    setUploading(category);
    setError("");
    try {
      await uploadProjectFile(projectId, category, file, replaces);
      setProject(await getProject(projectId));
    } catch (err) {
      setError(err.message);
    } finally {
      setUploading(null);
    }
  }

  async function handleRemove(file) {
    if (!window.confirm(`Remove ${file.original_filename} from this project?`)) return;
    setError("");
    try {
      await removeProjectFile(projectId, file.id);
      setProject((prev) => ({
        ...prev,
        files: prev.files.filter((item) => item.id !== file.id),
      }));
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleSend() {
    const text = draft.trim();
    if (!text || busy || !project) return;
    setBusy(true);
    setError("");
    const previousDraft = draft;
    setDraft("");
    try {
      const exchange = await sendProjectMessage(projectId, text);
      setProject((prev) => ({
        ...prev,
        title:
          prev.title === "Untitled Project"
            ? text.length > 64
              ? `${text.slice(0, 63)}…`
              : text
            : prev.title,
        messages: [...prev.messages, exchange.user_message, exchange.assistant_message],
      }));
    } catch (err) {
      setError(err.message);
      setDraft(previousDraft);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className={embedded ? "min-h-full" : "min-h-screen"}>
      {!embedded ? (
        <SiteHeader
          right={
            <NewSessionControl
              label="New session"
              className="whitespace-nowrap rounded-lg border border-line px-3 py-1.5 font-mono text-[9px] uppercase tracking-[0.16em] text-muted transition hover:border-amber/50 hover:text-amber"
            />
          }
        />
      ) : null}

      {booting ? (
        <main className="mx-auto flex min-h-[60vh] max-w-6xl items-center justify-center px-6">
          <div className="flex items-center gap-3 text-muted">
            <Spinner />
            <span className="font-mono text-[10px] uppercase tracking-[0.18em]">
              Opening project session…
            </span>
          </div>
        </main>
      ) : bootError ? (
        <main className="mx-auto flex min-h-[60vh] max-w-6xl items-center justify-center px-6">
          <div className="max-w-md rounded-xl border border-ember/35 bg-ember/[0.06] px-5 py-5 text-center">
            <p className="text-[13px] leading-relaxed text-ember">{bootError}</p>
            <div className="mt-4 flex flex-wrap items-center justify-center gap-2">
              <button
                type="button"
                onClick={() => {
                  setBooting(true);
                  setBootError("");
                  setAttempt((value) => value + 1);
                }}
                className="rounded-lg border border-ember/50 px-4 py-2 font-mono text-[10px] uppercase tracking-[0.16em] text-ember transition hover:bg-ember/10"
              >
                Retry
              </button>
              <button
                type="button"
                onClick={() => navigate(ROUTES.dashboard)}
                className="rounded-lg border border-line px-4 py-2 font-mono text-[10px] uppercase tracking-[0.16em] text-muted transition hover:border-amber/50 hover:text-amber"
              >
                Open Dashboard
              </button>
            </div>
          </div>
        </main>
      ) : project ? (
        <main className="mx-auto grid max-w-6xl gap-6 px-6 pb-24 pt-8 lg:grid-cols-[340px_minmax(0,1fr)]">
          <aside className="lg:sticky lg:top-6 lg:self-start">
            <div className="flex items-center justify-between gap-2">
              <p className="eyebrow">Production documents</p>
              <span className="rounded-full border border-ember/40 px-2 py-0.5 font-mono text-[8.5px] uppercase tracking-[0.14em] text-ember">
                Project Session
              </span>
            </div>
            <p className="mt-2 font-mono text-[9px] uppercase tracking-[0.14em] text-muted/60">
              {projectId} · {formatStamp(project.created_at)}
            </p>
            <p className="mt-2 text-[11px] leading-relaxed text-muted/80">
              One active file per category. Replacing keeps the old file until the new one
              is validated. Visual reference images stay in Query Studio.
            </p>
            <div className="mt-3 space-y-2 lg:max-h-[calc(100vh-230px)] lg:overflow-y-auto lg:pr-1">
              {PROJECT_CATEGORIES.map((category) => (
                <CategoryCard
                  key={category.id}
                  projectId={projectId}
                  category={category}
                  file={filesFor(category.id)}
                  uploading={uploading === category.id}
                  onUpload={handleUpload}
                  onRemove={handleRemove}
                />
              ))}
            </div>
          </aside>

          <section className="flex min-h-[70vh] flex-col">
            <div className="mb-4 flex flex-wrap items-baseline justify-between gap-2 border-b border-line/70 pb-4">
              <div className="min-w-0">
                <h1 className="truncate font-display text-[28px] leading-none text-ivory">
                  {project.title}
                </h1>
                <p className="mt-2 text-[12px] leading-relaxed text-muted">
                  Ask about scenes, characters, shot division or prompt workbooks. Answers use
                  this project's uploaded documents only.
                </p>
              </div>
              <span className="font-mono text-[9px] uppercase tracking-[0.14em] text-muted/60">
                {project.files.length} documents · {messages.length} messages
              </span>
            </div>

            <ErrorBanner message={error} onDismiss={() => setError("")} />

            <div className="flex-1 space-y-5">
              {messages.length === 0 ? (
                <div className="rounded-xl border border-line bg-panel/60 px-5 py-6">
                  <p className="eyebrow mb-2">Start with a document question</p>
                  <p className="max-w-xl text-[13px] leading-relaxed text-ivory/80">
                    Upload the screenplay and shot division, then ask what happens in a scene,
                    which characters appear, or what a shot prompt says. Unreadable files stay
                    listed so you can see what the assistant could not use.
                  </p>
                  <div className="mt-4 flex flex-wrap gap-2">
                    {EXAMPLES.map((example) => (
                      <button
                        key={example}
                        type="button"
                        onClick={() => setDraft(example)}
                        className="rounded-full border border-line px-3 py-1.5 text-[11.5px] text-muted transition hover:border-ember/50 hover:text-ivory"
                      >
                        {example}
                      </button>
                    ))}
                  </div>
                </div>
              ) : (
                messages.map((message) => (
                  <article
                    key={message.id}
                    className="rounded-xl border border-line bg-panel/70 px-4 py-3.5"
                  >
                    <div className="mb-1.5 flex items-center justify-between gap-2">
                      <span
                        className={[
                          "font-mono text-[9px] uppercase tracking-[0.16em]",
                          message.role === "user" ? "text-muted/80" : "text-ember",
                        ].join(" ")}
                      >
                        {message.role === "user" ? "You" : "IMG QA"}
                      </span>
                      <span className="font-mono text-[8.5px] uppercase tracking-[0.12em] text-muted/50">
                        {formatStamp(message.created_at)}
                      </span>
                    </div>
                    <p className="whitespace-pre-wrap text-[13px] leading-relaxed text-ivory/90">
                      {message.text}
                    </p>
                  </article>
                ))
              )}
              {busy ? (
                <div className="flex items-center gap-3 rounded-xl border border-line bg-panel px-4 py-3.5 text-muted">
                  <Spinner />
                  <span className="font-mono text-[10px] uppercase tracking-[0.16em]">
                    Reading production documents…
                  </span>
                </div>
              ) : null}
              <div ref={endRef} />
            </div>

            <div className="mt-4 rounded-xl border border-line bg-panel p-3">
              <label className="block">
                <span className="sr-only">Message the project assistant</span>
                <textarea
                  value={draft}
                  onChange={(event) => setDraft(event.target.value)}
                  onKeyDown={(event) => {
                    if (event.key === "Enter" && !event.shiftKey) {
                      event.preventDefault();
                      handleSend();
                    }
                  }}
                  rows={2}
                  placeholder="Ask about a scene, character, shot or prompt…"
                  disabled={busy}
                  className="w-full resize-none bg-transparent px-1 py-1 text-[13px] leading-relaxed text-ivory placeholder:text-muted/50 focus:outline-none"
                />
              </label>
              <div className="mt-2 flex items-center justify-between gap-2">
                <span className="font-mono text-[8.5px] uppercase tracking-[0.12em] text-muted/50">
                  Enter to send · Shift+Enter for a new line
                </span>
                <button
                  type="button"
                  onClick={handleSend}
                  disabled={busy || !draft.trim()}
                  className="rounded-lg bg-ember px-4 py-2 text-[12px] font-semibold text-ink transition hover:bg-ember/85 disabled:cursor-not-allowed disabled:opacity-50"
                >
                  {busy ? "Thinking…" : "Send"}
                </button>
              </div>
            </div>
          </section>
        </main>
      ) : null}

      <footer className="border-t border-line/70">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-2 px-6 py-5 font-mono text-[9px] uppercase tracking-[0.16em] text-muted/60">
          <span>IMG QA · Project session workspace</span>
          <span>Production documents · Gemini</span>
        </div>
      </footer>
    </div>
  );
}
