import { useEffect, useMemo, useState } from "react";
import NewSessionControl from "../components/NewSessionControl";
import SiteHeader from "../components/SiteHeader";
import { listSessions } from "../services/sessionApi";
import { listProjects } from "../services/projectApi";
import { listBatches } from "../services/batchApi";
import {
  batchStudioRoute,
  dashboardBatchRoute,
  dashboardProjectRoute,
  dashboardQueryRoute,
  navigate,
} from "../router";

const SORT_OPTIONS = [
  { value: "updated", label: "Last updated" },
  { value: "created", label: "Created date" },
  { value: "title", label: "Title" },
];

const TYPE_FILTERS = [
  { value: "all", label: "All" },
  { value: "query", label: "Query" },
  { value: "batch", label: "Batch" },
  { value: "project", label: "Project" },
];

const TYPE_META = {
  query: {
    label: "Query Session",
    badge: "border-sage/40 text-sage",
    dot: "bg-sage",
    accent: "border-l-sage hover:border-sage/60",
    action: "border-line text-muted hover:border-sage/50 hover:text-sage",
    cta: "Continue in Studio",
  },
  batch: {
    label: "Batch Session",
    badge: "border-amber/50 text-amber",
    dot: "bg-amber",
    accent: "border-l-amber hover:border-amber/60",
    action: "border-line text-muted hover:border-amber/50 hover:text-amber",
    cta: "Open Batch Studio",
  },
  project: {
    label: "Project Session",
    badge: "border-ember/40 text-ember",
    dot: "bg-ember",
    accent: "border-l-ember hover:border-ember/60",
    action: "border-line text-muted hover:border-ember/50 hover:text-ember",
    cta: "Open Project Studio",
  },
};

function formatMoment(iso) {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "Unknown";
  return date.toLocaleString([], {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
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

function Count({ label, value }) {
  return (
    <div className="rounded-lg border border-line/70 bg-ink/40 px-3 py-2">
      <dt className="font-mono text-[8.5px] uppercase tracking-[0.14em] text-muted/70">
        {label}
      </dt>
      <dd className="mt-0.5 font-mono text-[14px] tabular-nums text-ivory">{value}</dd>
    </div>
  );
}

function TypeBadge({ kind }) {
  const meta = TYPE_META[kind] ?? TYPE_META.query;
  return (
    <span
      className={[
        "inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 font-mono text-[8.5px] uppercase tracking-[0.14em]",
        meta.badge,
      ].join(" ")}
    >
      <span className={["h-1.5 w-1.5 rounded-full", meta.dot].join(" ")} />
      {meta.label}
    </span>
  );
}

function WorkItemCard({ item }) {
  const meta = TYPE_META[item.kind] ?? TYPE_META.query;
  const isQuery = item.kind === "query";
  const isBatch = item.kind === "batch";
  const href = isQuery
    ? dashboardQueryRoute(item.id)
    : isBatch
      ? dashboardBatchRoute(item.id)
      : dashboardProjectRoute(item.id);
  const openHref = isQuery
    ? `/studio/${encodeURIComponent(item.id)}`
    : isBatch
      ? batchStudioRoute(item.id)
      : `/projects/${encodeURIComponent(item.id)}`;
  const stats = isQuery
    ? [
        ["Assets", item.assetCount],
        ["Messages", item.messageCount],
        ["Reports", item.reportCount],
      ]
    : isBatch
      ? [
          ["Assets", item.assetCount],
          ["Scenes", item.sceneCount],
          ["Prompts", item.promptCount],
        ]
      : [
          ["Files", item.fileCount],
          ["Messages", item.messageCount],
          ["Ready", item.readyCount],
        ];

  return (
    <article
      className={[
        "group relative flex flex-col gap-4 rounded-xl border border-line border-l-2 bg-panel p-5 transition hover:bg-raised/40",
        meta.accent,
      ].join(" ")}
    >
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <TypeBadge kind={item.kind} />
            <span className="font-mono text-[9px] uppercase tracking-[0.16em] text-muted/60">
              {item.id} · {formatMoment(item.createdAt)}
            </span>
          </div>
          <h2 className="mt-2 line-clamp-2 font-display text-[21px] leading-tight text-ivory">
            {item.title}
          </h2>
        </div>
        <ArrowIcon />
      </div>

      <p className="line-clamp-2 min-h-[32px] text-[12px] leading-relaxed text-muted">
        {item.latest
          ? `“${item.latest}”`
          : isBatch
            ? `${item.sceneCount ?? 0} scenes resolved · status ${item.status ?? "draft"}`
            : "No conversation yet."}
      </p>

      <dl className="grid grid-cols-3 gap-2">
        {stats.map(([label, value]) => (
          <Count key={label} label={label} value={value} />
        ))}
      </dl>

      <div className="mt-auto flex flex-wrap items-center justify-between gap-2 border-t border-line/60 pt-3">
        <span className="font-mono text-[9px] uppercase tracking-[0.14em] text-muted/60">
          Updated {formatMoment(item.updatedAt)}
        </span>
        <button
          type="button"
          onClick={() => navigate(openHref)}
          className={[
            "relative z-10 rounded-lg border px-3 py-1.5 font-mono text-[9px] uppercase tracking-[0.16em] transition",
            meta.action,
          ].join(" ")}
        >
          {meta.cta}
        </button>
      </div>

      <a
        href={href}
        aria-label={`Open ${meta.label.toLowerCase()} details: ${item.title}`}
        onClick={(event) => {
          event.preventDefault();
          navigate(href);
        }}
        className="absolute inset-0 z-0 rounded-xl focus-visible:outline focus-visible:outline-2 focus-visible:outline-amber/60"
      />
    </article>
  );
}

function SkeletonCard() {
  return (
    <div className="animate-pulse rounded-xl border border-line bg-panel p-5">
      <div className="h-2.5 w-32 rounded bg-line/70" />
      <div className="mt-4 h-5 w-3/4 rounded bg-line/70" />
      <div className="mt-6 h-8 rounded bg-line/50" />
      <div className="mt-4 grid grid-cols-3 gap-2">
        <div className="h-12 rounded bg-line/50" />
        <div className="h-12 rounded bg-line/50" />
        <div className="h-12 rounded bg-line/50" />
      </div>
    </div>
  );
}

export default function Dashboard() {
  const [items, setItems] = useState([]);
  const [status, setStatus] = useState("loading");
  const [loadError, setLoadError] = useState("");
  const [query, setQuery] = useState("");
  const [sort, setSort] = useState("updated");
  const [typeFilter, setTypeFilter] = useState("all");

  async function load() {
    setStatus("loading");
    setLoadError("");
    try {
      const [sessions, batches, projects] = await Promise.all([
        listSessions({ limit: 200 }),
        listBatches({ limit: 200 }),
        listProjects({ limit: 200 }),
      ]);

      const queryItems = sessions.items.map((session) => ({
        kind: "query",
        id: session.session_id,
        title: session.title,
        createdAt: session.created_at,
        updatedAt: session.updated_at,
        latest: session.latest_message,
        assetCount: session.asset_count,
        messageCount: session.message_count,
        reportCount: session.report_count,
      }));

      const batchItems = batches.items.map((batch) => ({
        kind: "batch",
        id: batch.batch_id,
        title: batch.title,
        createdAt: batch.created_at,
        updatedAt: batch.updated_at,
        latest: batch.latest_message,
        assetCount: batch.asset_count,
        sceneCount: batch.scene_count,
        promptCount: batch.prompt_count,
        messageCount: batch.message_count,
        status: batch.status,
      }));

      const projectItems = projects.items.map((project) => ({
        kind: "project",
        id: project.project_id,
        title: project.title,
        createdAt: project.created_at,
        updatedAt: project.updated_at,
        latest: project.latest_message,
        fileCount: project.file_count,
        messageCount: project.message_count,
        readyCount: project.ready_file_count ?? project.file_count,
      }));

      setItems([...queryItems, ...batchItems, ...projectItems]);
      setStatus("ready");
    } catch (err) {
      setLoadError(err.message);
      setStatus("error");
    }
  }

  useEffect(() => {
    load();
  }, []);

  const visible = useMemo(() => {
    const needle = query.trim().toLowerCase();
    const filtered = items.filter((item) => {
      if (typeFilter !== "all" && item.kind !== typeFilter) return false;
      if (!needle) return true;
      return [item.title, item.latest ?? "", item.id].some((value) =>
        value.toLowerCase().includes(needle),
      );
    });

    const sorted = [...filtered];
    if (sort === "created") {
      sorted.sort((a, b) => new Date(b.createdAt) - new Date(a.createdAt));
    } else if (sort === "title") {
      sorted.sort((a, b) => a.title.localeCompare(b.title));
    } else {
      sorted.sort((a, b) => new Date(b.updatedAt) - new Date(a.updatedAt));
    }
    return sorted;
  }, [items, query, sort, typeFilter]);

  const queryCount = items.filter((item) => item.kind === "query").length;
  const batchCount = items.filter((item) => item.kind === "batch").length;
  const projectCount = items.filter((item) => item.kind === "project").length;

  return (
    <div className="min-h-screen">
      <SiteHeader />

      <main className="mx-auto max-w-6xl px-6 pb-24 pt-12">
        <section className="mb-8 flex flex-wrap items-end justify-between gap-6">
          <div>
            <p className="eyebrow mb-4">IMG QA · Session library</p>
            <h1 className="font-display text-[40px] leading-[1.08] tracking-[-0.01em] text-ivory sm:text-[52px]">
              Production <em className="text-amber-soft">Dashboard</em>
            </h1>
            <p className="mt-4 max-w-xl text-[13.5px] leading-relaxed text-muted">
              Query sessions keep image references and local visual evidence. Batch sessions
              turn scripts, references and shot workbooks into deterministic prompts. Project
              sessions keep production documents and prompt workbooks.
            </p>
          </div>
          <NewSessionControl
            label="New Session"
            className="inline-flex items-center gap-2.5 rounded-lg bg-amber px-5 py-3 text-[13px] font-semibold tracking-wide text-ink transition hover:bg-amber-soft disabled:cursor-not-allowed disabled:opacity-60"
          />
        </section>

        <div className="mb-6 flex flex-wrap items-center gap-3">
          <div className="flex items-center gap-1 rounded-lg border border-line bg-panel p-1">
            {TYPE_FILTERS.map((option) => {
              const active = typeFilter === option.value;
              return (
                <button
                  key={option.value}
                  type="button"
                  onClick={() => setTypeFilter(option.value)}
                  aria-pressed={active}
                  className={[
                    "rounded-md px-3 py-1.5 font-mono text-[9px] uppercase tracking-[0.16em] transition",
                    active ? "bg-raised text-ivory" : "text-muted hover:text-ivory",
                  ].join(" ")}
                >
                  {option.label}
                  <span className="ml-1.5 text-muted/60">
                    {option.value === "all"
                      ? items.length
                      : option.value === "query"
                        ? queryCount
                        : option.value === "batch"
                          ? batchCount
                          : projectCount}
                  </span>
                </button>
              );
            })}
          </div>

          <label className="min-w-[220px] flex-1">
            <span className="sr-only">Search sessions and projects</span>
            <input
              type="search"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="Search by title, last message or identifier…"
              className="w-full rounded-lg border border-line bg-panel px-3.5 py-2.5 text-[13px] text-ivory placeholder:text-muted/50 focus:border-amber/50 focus:outline-none"
            />
          </label>

          <label className="flex items-center gap-2">
            <span className="font-mono text-[9px] uppercase tracking-[0.16em] text-muted/70">
              Sort
            </span>
            <select
              value={sort}
              onChange={(event) => setSort(event.target.value)}
              className="rounded-lg border border-line bg-panel px-3 py-2.5 text-[12.5px] text-ivory focus:border-amber/50 focus:outline-none"
            >
              {SORT_OPTIONS.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
          </label>

          {status === "ready" ? (
            <span className="font-mono text-[9px] uppercase tracking-[0.16em] text-muted/60">
              {visible.length} of {items.length} items
            </span>
          ) : null}
        </div>

        {status === "loading" ? (
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3" aria-busy="true">
            <SkeletonCard />
            <SkeletonCard />
            <SkeletonCard />
          </div>
        ) : status === "error" ? (
          <div
            role="alert"
            className="rounded-xl border border-ember/35 bg-ember/[0.06] px-6 py-8 text-center"
          >
            <h2 className="font-display text-[24px] text-ember">
              Sessions could not be loaded
            </h2>
            <p className="mx-auto mt-2 max-w-md text-[13px] leading-relaxed text-ember/80">
              {loadError || "The IMG QA API did not respond."}
            </p>
            <button
              type="button"
              onClick={load}
              className="mt-5 rounded-lg border border-ember/50 px-4 py-2 font-mono text-[10px] uppercase tracking-[0.16em] text-ember transition hover:bg-ember/10"
            >
              Retry
            </button>
          </div>
        ) : items.length === 0 ? (
          <div className="rounded-xl border border-line bg-panel/60 px-6 py-12 text-center">
            <p className="eyebrow mb-3">Nothing here yet</p>
            <h2 className="font-display text-[28px] text-ivory">Start your first session</h2>
            <p className="mx-auto mt-2 max-w-md text-[13px] leading-relaxed text-muted">
              Choose a Query Session for image QA, a Batch Session for deterministic
              prompt generation, or a Project Session for production documents.
            </p>
            <div className="mt-6 flex justify-center">
              <NewSessionControl
                label="New Session"
                align="left"
                className="inline-flex items-center gap-2.5 rounded-lg bg-amber px-5 py-2.5 text-[13px] font-semibold tracking-wide text-ink transition hover:bg-amber-soft disabled:opacity-60"
              />
            </div>
          </div>
        ) : visible.length === 0 ? (
          <div className="rounded-xl border border-line bg-panel/60 px-6 py-10 text-center">
            <h2 className="font-display text-[24px] text-ivory">No matching items</h2>
            <p className="mt-2 text-[13px] text-muted">
              {query.trim()
                ? `Nothing matches “${query.trim()}”. Try a different title or clear the search.`
                : "No items of this type yet."}
            </p>
            <button
              type="button"
              onClick={() => {
                setQuery("");
                setTypeFilter("all");
              }}
              className="mt-4 rounded-lg border border-line px-4 py-2 font-mono text-[10px] uppercase tracking-[0.16em] text-muted transition hover:border-amber/50 hover:text-amber"
            >
              Clear filters
            </button>
          </div>
        ) : (
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {visible.map((item) => (
              <WorkItemCard key={`${item.kind}-${item.id}`} item={item} />
            ))}
          </div>
        )}
      </main>

      <footer className="border-t border-line/70">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-2 px-6 py-5 font-mono text-[9px] uppercase tracking-[0.16em] text-muted/60">
          <span>IMG QA · Production dashboard</span>
          <span>SQLAlchemy sessions · local CV · v0.7</span>
        </div>
      </footer>
    </div>
  );
}
