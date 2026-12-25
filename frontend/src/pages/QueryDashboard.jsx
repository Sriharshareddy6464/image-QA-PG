import { useEffect, useState } from "react";
import SiteHeader from "../components/SiteHeader";
import SampleDataBadge from "../features/query/SampleDataBadge";
import {
  navigate,
  queryFilesRoute,
  querySourceRoute,
  ROUTES,
} from "../router";
import { listSessions, subscribe } from "../services/queryStore";

const TYPE_STYLES = {
  query: { label: "Query", dot: "bg-sage", text: "text-sage" },
  batch: { label: "Batch", dot: "bg-amber", text: "text-amber" },
  project: { label: "Project", dot: "bg-ember", text: "text-ember" },
};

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

function openSession(session) {
  if (session.type === "batch") {
    navigate(ROUTES.workspaceBatch);
    return;
  }
  if (session.type === "project") {
    navigate(ROUTES.workspaceProject);
    return;
  }
  if (session.shots && session.shots.length > 0) {
    navigate(queryFilesRoute(session.id));
    return;
  }
  navigate(querySourceRoute(session.id));
}

export default function QueryDashboard() {
  const [sessions, setSessions] = useState(() => listSessions().slice(0, 8));

  useEffect(() => {
    setSessions(listSessions().slice(0, 8));
    return subscribe(() => {
      setSessions(listSessions().slice(0, 8));
    });
  }, []);

  const emptyCount = Math.max(0, 8 - sessions.length);

  return (
    <div className="flex min-h-screen flex-col">
      <SiteHeader right={<SampleDataBadge />} />

      <main className="mx-auto flex w-full max-w-6xl flex-1 flex-col px-6 py-8">
        <div
          className="grid flex-1 grid-cols-3 grid-rows-3 gap-4"
          style={{ minHeight: "540px" }}
        >
          {/* Block 1: New session */}
          <button
            type="button"
            onClick={() => navigate(ROUTES.workspace)}
            className="group flex h-full w-full flex-col items-start justify-between rounded-xl border border-line bg-panel p-6 text-left transition hover:border-amber/60 hover:bg-raised"
          >
            <span className="inline-flex h-10 w-10 items-center justify-center rounded-lg border border-amber/40 bg-amber/10 text-amber transition group-hover:bg-amber group-hover:text-ink">
              <PlusIcon />
            </span>
            <span className="font-display text-[28px] leading-tight text-ivory">
              New session
            </span>
          </button>

          {/* Blocks 2 to 9: Latest sessions */}
          {sessions.map((session) => {
            const meta = TYPE_STYLES[session.type] ?? TYPE_STYLES.query;
            return (
              <button
                key={session.id}
                type="button"
                onClick={() => openSession(session)}
                className="flex h-full w-full flex-col items-start justify-between rounded-xl border border-line bg-panel p-6 text-left transition hover:border-ivory/25 hover:bg-raised"
              >
                <span className="inline-flex items-center gap-2 font-mono text-[10px] uppercase tracking-[0.16em] text-muted">
                  <span className={["h-1.5 w-1.5 rounded-full", meta.dot].join(" ")} />
                  <span className={meta.text}>{meta.label}</span>
                </span>

                <span className="line-clamp-2 w-full font-display text-[24px] leading-snug text-ivory">
                  {session.title}
                </span>

                <span className="font-mono text-[10px] uppercase tracking-[0.14em] text-muted">
                  Updated {formatUpdated(session.updatedAt)}
                </span>
              </button>
            );
          })}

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
    </div>
  );
}
