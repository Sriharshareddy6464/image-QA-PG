import { useEffect, useMemo, useState } from "react";
import SiteHeader from "../components/SiteHeader";
import {
  SESSION_STORAGE_KEY,
  createSession,
  listSessions,
} from "../services/sessionApi";
import { dashboardSessionRoute, navigate, studioSessionRoute } from "../router";

const SORT_OPTIONS = [
  { value: "updated", label: "Last updated" },
  { value: "created", label: "Created date" },
  { value: "title", label: "Title" },
];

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

function SessionCard({ session }) {
  const detailHref = dashboardSessionRoute(session.session_id);

  return (
    <article className="group relative flex flex-col gap-4 rounded-xl border border-line bg-panel p-5 transition hover:border-amber/40 hover:bg-raised/40">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="font-mono text-[9px] uppercase tracking-[0.16em] text-muted/60">
            {session.session_id} · Created {formatMoment(session.created_at)}
          </p>
          <h2 className="mt-2 line-clamp-2 font-display text-[21px] leading-tight text-ivory">
            {session.title}
          </h2>
        </div>
        <ArrowIcon />
      </div>

      <p className="line-clamp-2 min-h-[32px] text-[12px] leading-relaxed text-muted">
        {session.latest_message ? `“${session.latest_message}”` : "No conversation yet."}
      </p>

      <dl className="grid grid-cols-3 gap-2">
        <Count label="Assets" value={session.asset_count} />
        <Count label="Messages" value={session.message_count} />
        <Count label="Reports" value={session.report_count} />
      </dl>

      <div className="mt-auto flex flex-wrap items-center justify-between gap-2 border-t border-line/60 pt-3">
        <span className="font-mono text-[9px] uppercase tracking-[0.14em] text-muted/60">
          Updated {formatMoment(session.updated_at)}
        </span>
        <button
          type="button"
          onClick={() => navigate(studioSessionRoute(session.session_id))}
          className="relative z-10 rounded-lg border border-line px-3 py-1.5 font-mono text-[9px] uppercase tracking-[0.16em] text-muted transition hover:border-amber/50 hover:text-amber"
        >
          Continue in Studio
        </button>
      </div>

      <a
        href={detailHref}
        aria-label={`Open session details: ${session.title}`}
        onClick={(event) => {
          event.preventDefault();
          navigate(detailHref);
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
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState("");

  async function load() {
    setStatus("loading");
    setLoadError("");
    try {
      const data = await listSessions({ limit: 200 });
      setItems(data.items);
      setStatus("ready");
    } catch (err) {
      setLoadError(err.message);
      setStatus("error");
    }
  }

  useEffect(() => {
    load();
  }, []);

  async function handleNewSession() {
    if (creating) return;
    setCreating(true);
    setCreateError("");
    try {
      const session = await createSession();
      window.localStorage.setItem(SESSION_STORAGE_KEY, session.session_id);
      navigate(studioSessionRoute(session.session_id));
    } catch (err) {
      setCreateError(err.message);
    } finally {
      setCreating(false);
    }
  }

  const visible = useMemo(() => {
    const needle = query.trim().toLowerCase();
    const filtered = needle
      ? items.filter((session) =>
          [session.title, session.latest_message ?? ""].some((value) =>
            value.toLowerCase().includes(needle),
          ),
        )
      : items;

    const sorted = [...filtered];
    if (sort === "created") {
      sorted.sort((a, b) => new Date(b.created_at) - new Date(a.created_at));
    } else if (sort === "title") {
      sorted.sort((a, b) => a.title.localeCompare(b.title));
    } else {
      sorted.sort((a, b) => new Date(b.updated_at) - new Date(a.updated_at));
    }
    return sorted;
  }, [items, query, sort]);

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
              Your production sessions, references, conversations, and QA history.
            </p>
          </div>
          <button
            type="button"
            onClick={handleNewSession}
            disabled={creating}
            className="inline-flex items-center gap-2.5 rounded-lg bg-amber px-5 py-3 text-[13px] font-semibold tracking-wide text-ink transition hover:bg-amber-soft disabled:cursor-not-allowed disabled:opacity-60"
          >
            {creating ? "Creating session…" : "New Session"}
            <ArrowIcon />
          </button>
        </section>

        {createError ? (
          <div
            role="alert"
            className="mb-6 flex items-start justify-between gap-3 rounded-lg border border-ember/35 bg-ember/[0.07] px-4 py-3 text-[12.5px] leading-relaxed text-ember"
          >
            <span className="flex items-start gap-2.5">
              <span className="mt-1.5 inline-block h-1.5 w-1.5 shrink-0 rounded-full bg-ember" />
              Could not create a session: {createError}
            </span>
            <button
              type="button"
              onClick={() => setCreateError("")}
              className="shrink-0 font-mono text-[10px] uppercase tracking-[0.14em] text-ember/70 transition hover:text-ember"
            >
              Dismiss
            </button>
          </div>
        ) : null}

        <div className="mb-6 flex flex-wrap items-center gap-3">
          <label className="min-w-[220px] flex-1">
            <span className="sr-only">Search sessions</span>
            <input
              type="search"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="Search sessions by title or last message…"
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
              {visible.length} of {items.length} sessions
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
            <h2 className="font-display text-[24px] text-ember">Sessions could not be loaded</h2>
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
            <p className="eyebrow mb-3">No sessions yet</p>
            <h2 className="font-display text-[28px] text-ivory">Start your first production</h2>
            <p className="mx-auto mt-2 max-w-md text-[13px] leading-relaxed text-muted">
              Sessions keep your references, conversation, and QA reports together so you can
              return to them later.
            </p>
            <button
              type="button"
              onClick={handleNewSession}
              disabled={creating}
              className="mt-6 inline-flex items-center gap-2.5 rounded-lg bg-amber px-5 py-2.5 text-[13px] font-semibold tracking-wide text-ink transition hover:bg-amber-soft disabled:opacity-60"
            >
              {creating ? "Creating session…" : "Create First Session"}
              <ArrowIcon />
            </button>
          </div>
        ) : visible.length === 0 ? (
          <div className="rounded-xl border border-line bg-panel/60 px-6 py-10 text-center">
            <h2 className="font-display text-[24px] text-ivory">No matching sessions</h2>
            <p className="mt-2 text-[13px] text-muted">
              Nothing matches “{query.trim()}”. Try a different title or clear the search.
            </p>
            <button
              type="button"
              onClick={() => setQuery("")}
              className="mt-4 rounded-lg border border-line px-4 py-2 font-mono text-[10px] uppercase tracking-[0.16em] text-muted transition hover:border-amber/50 hover:text-amber"
            >
              Clear search
            </button>
          </div>
        ) : (
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {visible.map((session) => (
              <SessionCard key={session.session_id} session={session} />
            ))}
          </div>
        )}
      </main>

      <footer className="border-t border-line/70">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-2 px-6 py-5 font-mono text-[9px] uppercase tracking-[0.16em] text-muted/60">
          <span>IMG QA · Production dashboard</span>
          <span>SQLite sessions · v0.5</span>
        </div>
      </footer>
    </div>
  );
}
