import { useCallback, useEffect, useId, useRef, useState } from "react";
import SiteHeader from "../components/SiteHeader";
import {
  batchStudioRoute,
  navigate,
  projectStudioRoute,
  queryCheckRoute,
  queryFilesRoute,
  querySourceRoute,
  ROUTES,
  studioSessionRoute,
} from "../router";
import { createBatch, listBatches } from "../services/batchApi";
import { createProject, listProjects } from "../services/projectApi";
import { getLatestRun, listSessions as listQuerySessions } from "../services/queryStore";
import { listSessions as listLegacySessions } from "../services/sessionApi";

const TYPE_STYLES = {
  query: { label: "Query", dot: "bg-sage", text: "text-sage" },
  batch: { label: "Batch", dot: "bg-amber", text: "text-amber" },
  project: { label: "Project", dot: "bg-ember", text: "text-ember" },
  legacy: { label: "Old chat", dot: "bg-muted", text: "text-muted" },
};

const CHOOSER_OPTIONS = [
  {
    key: "query",
    title: "Query",
    description:
      "Check production shots against master shots. You need: master shots, shots, and the shot sheets if you have them.",
    accent: "text-sage",
    dot: "bg-sage",
    hoverBorder: "hover:border-sage/60",
  },
  {
    key: "batch",
    title: "Batch",
    description: "Turn scripts and references into prompts for many shots.",
    accent: "text-amber",
    dot: "bg-amber",
    hoverBorder: "hover:border-amber/60",
  },
  {
    key: "project",
    title: "Project",
    description: "Work with the full script, characters and shot sheets of one video.",
    accent: "text-ember",
    dot: "bg-ember",
    hoverBorder: "hover:border-ember/60",
  },
];

function PlusIcon() {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.5"
      className="h-5 w-5"
      aria-hidden="true"
    >
      <path d="M12 5v14M5 12h14" strokeLinecap="round" />
    </svg>
  );
}

function CloseIcon() {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.75"
      className="h-4 w-4"
      aria-hidden="true"
    >
      <path d="M6 6l12 12M18 6L6 18" strokeLinecap="round" />
    </svg>
  );
}

function formatUpdated(iso) {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "Unknown";
  return date.toLocaleString([], {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function NewSessionDialog({ open, creating, error, onClose, onPick }) {
  const titleId = useId();
  const dialogRef = useRef(null);
  const firstBtnRef = useRef(null);

  useEffect(() => {
    if (!open) return undefined;
    firstBtnRef.current?.focus();

    function handleKeyDown(event) {
      if (event.key === "Escape") {
        event.preventDefault();
        if (!creating) onClose();
        return;
      }
      if (event.key !== "Tab" || !dialogRef.current) return;
      const focusables = dialogRef.current.querySelectorAll(
        'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])',
      );
      if (focusables.length === 0) return;
      const first = focusables[0];
      const last = focusables[focusables.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    }

    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, [open, creating, onClose]);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-ink/80 p-4 backdrop-blur-sm"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget && !creating) {
          onClose();
        }
      }}
    >
      <div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        className="w-full max-w-3xl rounded-2xl border border-line bg-panel p-6 shadow-2xl"
      >
        <div className="flex items-start justify-between gap-4">
          <div>
            <h2 id={titleId} className="font-display text-[30px] leading-tight text-ivory">
              New session
            </h2>
            <p className="mt-1 text-[13.5px] text-muted">Choose what you want to do.</p>
          </div>
          <button
            type="button"
            disabled={Boolean(creating)}
            onClick={onClose}
            aria-label="Close new session dialog"
            className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-line text-muted transition hover:border-ivory/40 hover:text-ivory disabled:opacity-40"
          >
            <CloseIcon />
          </button>
        </div>

        {error ? (
          <p
            role="alert"
            className="mt-4 rounded-lg border border-ember/40 bg-ember/10 px-3.5 py-2.5 text-[12.5px] text-ember"
          >
            {error}
          </p>
        ) : null}

        <div className="mt-5 grid gap-3 sm:grid-cols-3">
          {CHOOSER_OPTIONS.map((opt, idx) => {
            const isBusy = creating === opt.key;
            return (
              <button
                key={opt.key}
                ref={idx === 0 ? firstBtnRef : undefined}
                type="button"
                disabled={Boolean(creating)}
                onClick={() => onPick(opt.key)}
                className={[
                  "flex h-full flex-col items-start justify-between gap-4 rounded-xl border border-line bg-ink p-5 text-left transition hover:bg-raised disabled:cursor-wait disabled:opacity-60",
                  opt.hoverBorder,
                ].join(" ")}
              >
                <div className="flex items-center gap-2 font-mono text-[10px] uppercase tracking-[0.16em]">
                  <span className={["h-1.5 w-1.5 rounded-full", opt.dot].join(" ")} />
                  <span className={opt.accent}>{opt.title}</span>
                </div>
                <p className="text-[13px] leading-relaxed text-ivory/90">{opt.description}</p>
                <span className="font-mono text-[10px] uppercase tracking-[0.14em] text-muted">
                  {isBusy ? "Opening..." : `Start ${opt.title}`}
                </span>
              </button>
            );
          })}
        </div>
      </div>
    </div>
  );
}

export default function QueryDashboard() {
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(true);
  const [failedSources, setFailedSources] = useState([]);

  const [chooserOpen, setChooserOpen] = useState(false);
  const [creatingType, setCreatingType] = useState(null);
  const [createError, setCreateError] = useState("");
  const newSessionBtnRef = useRef(null);

  const load = useCallback(async () => {
    setLoading(true);
    setFailedSources([]);

    const [queryResult, legacyResult, batchResult, projectResult] =
      await Promise.allSettled([
        listQuerySessions({ limit: 50, offset: 0 }),
        listLegacySessions({ limit: 50, offset: 0 }),
        listBatches({ limit: 50, offset: 0 }),
        listProjects({ limit: 50, offset: 0 }),
      ]);

    const combined = [];
    const failed = [];

    if (queryResult.status === "fulfilled") {
      for (const item of queryResult.value?.items ?? []) {
        combined.push({
          key: `query-${item.id}`,
          source: "query",
          type: "query",
          id: item.id,
          title: item.title || "Untitled query session",
          updatedAt: item.updatedAt,
          shotCount: item.shotCount ?? 0,
        });
      }
    } else {
      failed.push("query sessions");
    }

    if (legacyResult.status === "fulfilled") {
      for (const item of legacyResult.value?.items ?? []) {
        combined.push({
          key: `legacy-${item.session_id}`,
          source: "legacy",
          type: "legacy",
          id: item.session_id,
          title: item.title || "Untitled chat",
          updatedAt: item.updated_at,
          shotCount: 0,
        });
      }
    } else {
      failed.push("old chats");
    }

    if (batchResult.status === "fulfilled") {
      for (const item of batchResult.value?.items ?? []) {
        combined.push({
          key: `batch-${item.batch_id}`,
          source: "batch",
          type: "batch",
          id: item.batch_id,
          title: item.title || "Untitled batch session",
          updatedAt: item.updated_at,
          shotCount: 0,
        });
      }
    } else {
      failed.push("batches");
    }

    if (projectResult.status === "fulfilled") {
      for (const item of projectResult.value?.items ?? []) {
        combined.push({
          key: `project-${item.project_id}`,
          source: "project",
          type: "project",
          id: item.project_id,
          title: item.title || "Untitled project session",
          updatedAt: item.updated_at,
          shotCount: 0,
        });
      }
    } else {
      failed.push("projects");
    }

    combined.sort((a, b) => new Date(b.updatedAt) - new Date(a.updatedAt));
    setItems(combined.slice(0, 8));
    setFailedSources(failed);
    setLoading(false);
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  function closeChooser() {
    setChooserOpen(false);
    setCreateError("");
    window.requestAnimationFrame(() => {
      newSessionBtnRef.current?.focus();
    });
  }

  async function handlePickType(key) {
    if (creatingType) return;
    setCreateError("");

    if (key === "query") {
      setChooserOpen(false);
      navigate(ROUTES.studioQuery);
      return;
    }

    setCreatingType(key);
    try {
      if (key === "batch") {
        const batch = await createBatch();
        setChooserOpen(false);
        navigate(batchStudioRoute(batch.batch_id));
      } else if (key === "project") {
        const project = await createProject();
        setChooserOpen(false);
        navigate(projectStudioRoute(project.project_id));
      }
    } catch (err) {
      setCreateError(err?.message || "Could not create session.");
    } finally {
      setCreatingType(null);
    }
  }

  async function openDashboardItem(item) {
    if (item.source === "query") {
      // A session with 0 shots can never have a run, so skip the /runs/latest lookup.
      if (item.shotCount === 0) {
        navigate(querySourceRoute(item.id));
        return;
      }
      // Open the step the person was at: results if a run exists, else shots.
      try {
        await getLatestRun(item.id);
        navigate(queryCheckRoute(item.id));
        return;
      } catch (err) {
        if (err?.status !== 404) {
          // If backend check lookup failed transiently, fall back to shots.
        }
      }
      navigate(queryFilesRoute(item.id));
      return;
    }
    if (item.source === "legacy") {
      navigate(studioSessionRoute(item.id));
      return;
    }
    if (item.source === "batch") {
      navigate(batchStudioRoute(item.id));
      return;
    }
    if (item.source === "project") {
      navigate(projectStudioRoute(item.id));
    }
  }

  const emptyCount = loading ? 0 : Math.max(0, 8 - items.length);

  return (
    <div className="flex min-h-screen flex-col">
      <SiteHeader />

      <main className="mx-auto flex w-full max-w-6xl flex-1 flex-col gap-4 px-6 py-8">
        {failedSources.length > 0 ? (
          <div
            role="status"
            className="flex flex-wrap items-center justify-between gap-3 px-1 text-[12.5px] text-muted"
          >
            <span>Could not load {failedSources.join(", ")}.</span>
            <button
              type="button"
              onClick={load}
              className="font-mono text-[10px] uppercase tracking-[0.16em] text-amber transition hover:text-amber-soft"
            >
              Retry
            </button>
          </div>
        ) : null}

        <div
          className="grid flex-1 grid-cols-3 grid-rows-3 gap-4"
          style={{ minHeight: "540px" }}
          aria-busy={loading ? "true" : undefined}
        >
          {/* Block 1: New session */}
          <button
            ref={newSessionBtnRef}
            type="button"
            onClick={() => {
              setCreateError("");
              setChooserOpen(true);
            }}
            className="group flex h-full w-full flex-col items-start justify-between rounded-xl border border-line bg-panel p-6 text-left transition hover:border-amber/60 hover:bg-raised"
          >
            <span className="inline-flex h-10 w-10 items-center justify-center rounded-lg border border-amber/40 bg-amber/10 text-amber transition group-hover:bg-amber group-hover:text-ink">
              <PlusIcon />
            </span>
            <span className="font-display text-[28px] leading-tight text-ivory">
              New session
            </span>
          </button>

          {/* Blocks 2 to 9: Loading placeholders */}
          {loading
            ? Array.from({ length: 8 }).map((_, index) => (
                <div
                  key={`loading-${index}`}
                  aria-hidden="true"
                  className="h-full w-full animate-pulse rounded-xl border border-line/40 bg-panel/40"
                />
              ))
            : null}

          {/* Blocks 2 to 9: Latest sessions */}
          {!loading
            ? items.map((item) => {
                const meta = TYPE_STYLES[item.type] ?? TYPE_STYLES.query;
                return (
                  <button
                    key={item.key}
                    type="button"
                    onClick={() => openDashboardItem(item)}
                    className="flex h-full w-full flex-col items-start justify-between rounded-xl border border-line bg-panel p-6 text-left transition hover:border-ivory/25 hover:bg-raised"
                  >
                    <span className="inline-flex items-center gap-2 font-mono text-[10px] uppercase tracking-[0.16em] text-muted">
                      <span
                        className={["h-1.5 w-1.5 rounded-full", meta.dot].join(" ")}
                      />
                      <span className={meta.text}>{meta.label}</span>
                    </span>

                    <span className="line-clamp-2 w-full font-display text-[24px] leading-snug text-ivory">
                      {item.title}
                    </span>

                    <span className="font-mono text-[10px] uppercase tracking-[0.14em] text-muted">
                      Updated {formatUpdated(item.updatedAt)}
                    </span>
                  </button>
                );
              })
            : null}

          {/* Remaining empty quiet blocks */}
          {Array.from({ length: emptyCount }).map((_, index) => (
            <div
              key={`empty-${index}`}
              aria-hidden="true"
              className="h-full w-full rounded-xl border border-line/40 bg-panel/25"
            />
          ))}
        </div>
      </main>

      <NewSessionDialog
        open={chooserOpen}
        creating={creatingType}
        error={createError}
        onClose={closeChooser}
        onPick={handlePickType}
      />
    </div>
  );
}
