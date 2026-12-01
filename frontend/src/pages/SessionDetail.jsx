import { useEffect, useMemo, useState } from "react";
import ChatMessageBubble from "../components/ChatMessageBubble";
import CorrectedPrompt from "../components/CorrectedPrompt";
import QAReport from "../components/QAReport";
import SiteHeader from "../components/SiteHeader";
import { getSession, imageUrl } from "../services/sessionApi";
import { navigate, ROUTES, studioSessionRoute } from "../router";

const ROLE_GROUPS = [
  { role: "character", prefix: "C", label: "Character references" },
  { role: "environment", prefix: "E", label: "Environment references" },
  { role: "mastershot", prefix: "M", label: "Mastershot references" },
  { role: "generated", prefix: "G", label: "Generated / production images" },
];

function labelsFor(assets) {
  const counters = {};
  const labels = {};
  for (const asset of assets) {
    const prefix = { character: "C", environment: "E", mastershot: "M", generated: "G" }[
      asset.role
    ];
    counters[prefix] = (counters[prefix] ?? 0) + 1;
    labels[asset.id] = `${prefix}${counters[prefix]}`;
  }
  return labels;
}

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

function countLabel(count, singular, plural) {
  return `${count} ${count === 1 ? singular : plural}`;
}

function deriveTitle(session) {
  const firstUser = session.messages.find((message) => message.role === "user")?.text;
  const text = (firstUser || session.original_prompt || "").replace(/\s+/g, " ").trim();
  if (!text) return "Untitled Session";
  return text.length <= 64 ? text : `${text.slice(0, 63).trimEnd()}…`;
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

function Section({ id, title, note, children }) {
  return (
    <section aria-labelledby={id} className="scroll-mt-6">
      <div className="mb-4 flex flex-wrap items-baseline justify-between gap-2 border-b border-line/70 pb-3">
        <h2 id={id} className="font-display text-[24px] leading-tight text-ivory">
          {title}
        </h2>
        {note ? (
          <span className="font-mono text-[9px] uppercase tracking-[0.14em] text-muted/60">
            {note}
          </span>
        ) : null}
      </div>
      {children}
    </section>
  );
}

function Stat({ label, value }) {
  return (
    <div className="rounded-lg border border-line/70 bg-ink/40 px-4 py-3">
      <p className="font-mono text-[9px] uppercase tracking-[0.14em] text-muted/70">{label}</p>
      <p className="mt-1 font-mono text-[20px] tabular-nums text-ivory">{value}</p>
    </div>
  );
}

function AssetRow({ sessionId, asset, label, roleLabel }) {
  return (
    <a
      href={imageUrl(sessionId, asset.id)}
      target="_blank"
      rel="noopener noreferrer"
      className="group flex items-center gap-3 rounded-lg border border-line bg-panel px-3 py-3 transition hover:border-amber/50 hover:bg-raised/60"
    >
      <img
        src={imageUrl(sessionId, asset.id)}
        alt={`${roleLabel} ${asset.filename}`}
        loading="lazy"
        className="h-16 w-16 shrink-0 rounded-md border border-line object-cover"
      />
      <div className="min-w-0">
        <p className="truncate text-[12.5px] font-medium text-ivory">
          <span className="font-mono text-[10px] text-amber">{label}</span> · {asset.filename}
        </p>
        <p className="mt-1 font-mono text-[8.5px] uppercase tracking-[0.12em] text-muted/60">
          {asset.mime_type} · {formatBytes(asset.size_bytes)} · {formatMoment(asset.created_at)}
        </p>
        <span className="mt-1 inline-block font-mono text-[8.5px] uppercase tracking-[0.14em] text-amber/80 group-hover:text-amber">
          Open preview ↗
        </span>
      </div>
    </a>
  );
}

export default function SessionDetail({ sessionId }) {
  const [session, setSession] = useState(null);
  const [status, setStatus] = useState("loading");
  const [error, setError] = useState("");

  async function load() {
    setStatus("loading");
    setError("");
    try {
      const data = await getSession(sessionId);
      setSession(data);
      setStatus("ready");
    } catch (err) {
      setError(err.message);
      setStatus(err.status === 404 ? "notfound" : "error");
    }
  }

  useEffect(() => {
    load();
  }, [sessionId]);

  const assetsById = useMemo(
    () => new Map((session?.assets ?? []).map((asset) => [asset.id, asset])),
    [session],
  );
  const labels = useMemo(() => labelsFor(session?.assets ?? []), [session]);

  const reports = useMemo(
    () => (session?.messages ?? []).filter((message) => message.report || message.corrected_prompt),
    [session],
  );

  const backButton = (
    <button
      type="button"
      onClick={() => navigate(ROUTES.dashboard)}
      className="inline-flex items-center gap-2 font-mono text-[10px] uppercase tracking-[0.16em] text-muted transition hover:text-amber"
    >
      <ArrowLeftIcon />
      Back to Dashboard
    </button>
  );

  if (status === "loading") {
    return (
      <div className="min-h-screen">
        <SiteHeader />
        <main className="mx-auto flex min-h-[60vh] max-w-6xl items-center justify-center px-6">
          <div className="flex items-center gap-3 text-muted">
            <span className="h-4 w-4 animate-spin rounded-full border-2 border-muted/30 border-t-amber" />
            <span className="font-mono text-[10px] uppercase tracking-[0.18em]">
              Loading session…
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
              {status === "notfound" ? "Session not found" : "Could not load this session"}
            </h1>
            <p className="mt-2 text-[13px] leading-relaxed text-muted">
              {status === "notfound"
                ? "This session may have been deleted, or the link is out of date."
                : error || "The IMG QA API did not respond."}
            </p>
            <div className="mt-5 flex flex-wrap items-center justify-center gap-2">
              {status === "error" ? (
                <button
                  type="button"
                  onClick={load}
                  className="rounded-lg border border-amber/50 px-4 py-2 font-mono text-[10px] uppercase tracking-[0.16em] text-amber transition hover:bg-amber/10"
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

  const title = deriveTitle(session);
  const lastMessage = session.messages[session.messages.length - 1];

  return (
    <div className="min-h-screen">
      <SiteHeader />

      <main className="mx-auto max-w-5xl px-6 pb-24 pt-8">
        <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
          {backButton}
          <button
            type="button"
            onClick={() => navigate(studioSessionRoute(session.session_id))}
            className="inline-flex items-center gap-2.5 rounded-lg bg-amber px-5 py-2.5 text-[12.5px] font-semibold tracking-wide text-ink transition hover:bg-amber-soft"
          >
            Continue in Studio
            <ArrowIcon />
          </button>
        </div>

        <header className="mb-8">
          <p className="eyebrow mb-3">
            <span className="text-sage">Query Session</span> · {session.session_id} · Created{" "}
            {formatMoment(session.created_at)}
          </p>
          <h1 className="font-display text-[34px] leading-[1.1] text-ivory sm:text-[42px]">
            {title}
          </h1>
          <p className="mt-3 font-mono text-[9px] uppercase tracking-[0.14em] text-muted/60">
            Last updated {formatMoment(session.updated_at)}
          </p>
        </header>

        <div className="space-y-12">
          <Section id="overview" title="Overview" note="Read-only review">
            <div className="grid gap-2.5 sm:grid-cols-3">
              <Stat label="Assets" value={session.assets.length} />
              <Stat label="Messages" value={session.messages.length} />
              <Stat label="QA reports" value={reports.filter((m) => m.report).length} />
            </div>
            <div className="mt-3 rounded-lg border border-line/70 bg-panel/60 px-4 py-3">
              <p className="font-mono text-[9px] uppercase tracking-[0.14em] text-muted/60">
                Latest activity
              </p>
              <p className="mt-1.5 line-clamp-2 text-[12.5px] leading-relaxed text-ivory/80">
                {lastMessage ? lastMessage.text : "No conversation in this session yet."}
              </p>
            </div>
          </Section>

          <Section id="inputs" title="Inputs & references" note="Uploaded through Studio">
            <div className="mb-4 rounded-lg border border-line bg-panel/70 px-4 py-4">
              <p className="eyebrow mb-2">Original prompt</p>
              {session.original_prompt.trim() ? (
                <p className="whitespace-pre-wrap text-[13px] leading-relaxed text-ivory/85">
                  {session.original_prompt}
                </p>
              ) : (
                <p className="text-[12.5px] text-muted">
                  No original prompt has been saved for this session yet.
                </p>
              )}
            </div>

            <div className="space-y-4">
              {ROLE_GROUPS.map(({ role, label, prefix }) => {
                const group = session.assets.filter((asset) => asset.role === role);
                return (
                  <div key={role}>
                    <div className="mb-2 flex items-baseline justify-between gap-2">
                      <h3 className="eyebrow">
                        <span className="text-amber">{prefix}</span> · {label}
                      </h3>
                      <span className="font-mono text-[9px] uppercase tracking-[0.14em] text-muted/50">
                        {group.length} file{group.length === 1 ? "" : "s"}
                      </span>
                    </div>
                    {group.length ? (
                      <div className="grid gap-2 sm:grid-cols-2">
                        {group.map((asset) => (
                          <AssetRow
                            key={asset.id}
                            sessionId={session.session_id}
                            asset={asset}
                            label={labels[asset.id]}
                            roleLabel={label}
                          />
                        ))}
                      </div>
                    ) : (
                      <p className="rounded-lg border border-line/50 bg-ink/30 px-3 py-2 text-[11.5px] text-muted/70">
                        No {label.toLowerCase()} uploaded.
                      </p>
                    )}
                  </div>
                );
              })}
            </div>
          </Section>

          <Section
            id="conversation"
            title="Conversation"
            note={`${countLabel(session.messages.length, "message", "messages")} · chronological`}
          >
            {session.messages.length ? (
              <div className="space-y-5 rounded-xl border border-line/70 bg-panel/40 px-4 py-5 sm:px-6">
                {session.messages.map((message) => (
                  <ChatMessageBubble
                    key={message.id}
                    message={message}
                    sessionId={session.session_id}
                    assetsById={assetsById}
                  />
                ))}
              </div>
            ) : (
              <div className="rounded-xl border border-line bg-panel/60 px-5 py-6">
                <p className="text-[13px] leading-relaxed text-muted">
                  This session has no messages yet. Open it in Studio to ask the first
                  production question.
                </p>
              </div>
            )}
          </Section>

          <Section
            id="reports"
            title="QA reports"
            note={`${countLabel(reports.filter((m) => m.report).length, "report", "reports")} · ${countLabel(
              reports.filter((m) => m.corrected_prompt).length,
              "corrected prompt",
              "corrected prompts",
            )}`}
          >
            {reports.length ? (
              <div className="space-y-3">
                {reports.map((message) => (
                  <details
                    key={message.id}
                    className="group rounded-xl border border-line bg-panel/60 open:bg-panel"
                  >
                    <summary className="flex cursor-pointer flex-wrap items-center justify-between gap-2 px-4 py-3.5">
                      <span className="flex items-center gap-2.5">
                        <span className="font-mono text-[10px] uppercase tracking-[0.14em] text-muted">
                          {message.report ? "QA report" : "Corrected prompt"}
                        </span>
                        <span className="font-mono text-[9px] text-muted/50">
                          {formatMoment(message.created_at)} · message {message.id.slice(0, 6)}
                        </span>
                      </span>
                      <span className="flex items-center gap-2">
                        {message.report ? (
                          <span
                            className={[
                              "rounded-full border px-2 py-0.5 font-mono text-[8.5px] uppercase tracking-[0.14em]",
                              message.report.status === "pass"
                                ? "border-sage/40 text-sage"
                                : "border-amber/50 text-amber",
                            ].join(" ")}
                          >
                            {message.report.status === "pass" ? "Pass" : "Needs revision"}
                          </span>
                        ) : null}
                        <span className="font-mono text-[9px] uppercase tracking-[0.14em] text-muted/60 group-open:hidden">
                          Open
                        </span>
                        <span className="hidden font-mono text-[9px] uppercase tracking-[0.14em] text-muted/60 group-open:inline">
                          Close
                        </span>
                      </span>
                    </summary>
                    <div className="space-y-3 border-t border-line/70 px-4 py-4">
                      {message.report ? <QAReport report={message.report} /> : null}
                      {message.corrected_prompt ? (
                        <CorrectedPrompt prompt={message.corrected_prompt} />
                      ) : null}
                    </div>
                  </details>
                ))}
              </div>
            ) : (
              <div className="rounded-xl border border-line bg-panel/60 px-5 py-6">
                <p className="text-[13px] leading-relaxed text-muted">
                  No QA reports or corrected prompts have been requested in this session yet.
                  Ask for one in Studio to review it here later.
                </p>
              </div>
            )}
          </Section>
        </div>
      </main>

      <footer className="border-t border-line/70">
        <div className="mx-auto flex max-w-5xl flex-wrap items-center justify-between gap-2 px-6 py-5 font-mono text-[9px] uppercase tracking-[0.16em] text-muted/60">
          <span>IMG QA · Session review</span>
          <span>Read-only · continue in Studio to edit</span>
        </div>
      </footer>
    </div>
  );
}
