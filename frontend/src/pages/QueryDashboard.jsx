import { useCallback, useEffect, useState } from "react";
import SiteHeader from "../components/SiteHeader";
import {
  batchStudioRoute,
  navigate,
  projectStudioRoute,
  queryFilesRoute,
  querySourceRoute,
  ROUTES,
  studioSessionRoute,
} from "../router";
import { listBatches } from "../services/batchApi";
import { listProjects } from "../services/projectApi";
import { listSessions as listQuerySessions } from "../services/queryStore";
import { listSessions as listLegacySessions } from "../services/sessionApi";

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

function openDashboardItem(item) {
  if (item.source === "query") {
    if (item.shotCount > 0) {
      navigate(queryFilesRoute(item.id));
    } else {
      navigate(querySourceRoute(item.id));
    }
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

export default function QueryDashboard() {
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(true);
  const [failedSources, setFailedSources] = useState([]);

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
          type: "query",
          id: item.session_id,
          title: item.title || "Untitled query session",
          updatedAt: item.updated_at,
          shotCount: 0,
        });
      }
    } else {
      failed.push("older query sessions");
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
    </div>
  );
}
