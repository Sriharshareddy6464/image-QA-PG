import { useState } from "react";
import { navigate, ROUTES } from "../../router";

function FrameMark() {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.5"
      className="h-[18px] w-[18px] shrink-0 text-amber"
      aria-hidden="true"
    >
      <rect x="3" y="3" width="18" height="18" rx="2.5" />
      <path d="M3 9h18M9 9v12" opacity="0.55" />
    </svg>
  );
}

function SidebarToggleIcon({ collapsed }) {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.5"
      className="h-4 w-4 shrink-0"
      aria-hidden="true"
    >
      <rect x="3" y="4" width="18" height="16" rx="2" />
      <path d="M9 4v16" />
      {collapsed ? (
        <path d="M13 9l3 3-3 3" strokeLinecap="round" strokeLinejoin="round" />
      ) : (
        <path d="M16 9l-3 3 3 3" strokeLinecap="round" strokeLinejoin="round" />
      )}
    </svg>
  );
}

function QueryIcon() {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.5"
      className="h-4 w-4 shrink-0"
      aria-hidden="true"
    >
      <rect x="4" y="5" width="16" height="14" rx="2" />
      <circle cx="9.5" cy="10" r="1.5" />
      <path d="M4 16l5-4 4 3 3-2 4 3" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

function BatchIcon() {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.5"
      className="h-4 w-4 shrink-0"
      aria-hidden="true"
    >
      <rect x="4" y="4" width="16" height="5" rx="1.5" />
      <rect x="4" y="11" width="16" height="5" rx="1.5" />
      <path d="M7 19h10" strokeLinecap="round" />
    </svg>
  );
}

function ProjectIcon() {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.5"
      className="h-4 w-4 shrink-0"
      aria-hidden="true"
    >
      <path
        d="M3.5 7.5A2 2 0 0 1 5.5 5.5h4l2 2h7a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2v-10Z"
        strokeLinejoin="round"
      />
    </svg>
  );
}

const NAV_ITEMS = [
  { key: "query", label: "Query session", Icon: QueryIcon },
  { key: "batch", label: "Batch session", Icon: BatchIcon },
  { key: "project", label: "Project session", Icon: ProjectIcon },
];

const SESSION_TYPE_LABEL = {
  query: "Query session",
  batch: "Batch session",
  project: "Project session",
  chat: "Old chat",
};

export default function WorkspaceShell({
  activeItem = null,
  onSelectItem,
  creatingItem = null,
  navError = "",
  topBar = null,
  headerRight = null,
  children,
}) {
  const [collapsed, setCollapsed] = useState(false);
  const typeLabel = activeItem ? SESSION_TYPE_LABEL[activeItem] ?? "" : "";

  return (
    <div className="fixed inset-0 flex flex-col overflow-hidden">
      <header className="shrink-0 border-b border-line/70">
        <div className="flex h-14 items-center justify-between gap-4 px-5">
          <div className="flex min-w-0 items-center gap-3">
            <a
              href={ROUTES.dashboard}
              onClick={(event) => {
                event.preventDefault();
                navigate(ROUTES.dashboard);
              }}
              aria-label="IMG QA dashboard"
              className="flex shrink-0 items-center gap-2.5 whitespace-nowrap"
            >
              <FrameMark />
              <span className="text-[13px] font-semibold tracking-[0.08em] text-ivory">
                IMG QA
              </span>
            </a>

            <span className="h-4 w-px shrink-0 bg-line" aria-hidden="true" />

            <nav aria-label="Breadcrumb" className="flex min-w-0 items-center gap-2 truncate">
              <a
                href={ROUTES.dashboard}
                onClick={(event) => {
                  event.preventDefault();
                  navigate(ROUTES.dashboard);
                }}
                className="whitespace-nowrap font-mono text-[10px] uppercase tracking-[0.16em] text-muted transition hover:text-ivory"
              >
                Dashboard
              </a>
              <span className="font-mono text-[10px] text-muted/60" aria-hidden="true">
                /
              </span>
              <span className="whitespace-nowrap font-mono text-[10px] uppercase tracking-[0.16em] text-ivory">
                Studio
              </span>
              {typeLabel ? (
                <>
                  <span className="font-mono text-[10px] text-muted/60" aria-hidden="true">
                    /
                  </span>
                  <span className="truncate font-mono text-[10px] uppercase tracking-[0.16em] text-amber-soft">
                    {typeLabel}
                  </span>
                </>
              ) : null}
            </nav>
          </div>

          {headerRight ? <div className="flex shrink-0 items-center gap-3">{headerRight}</div> : null}
        </div>
      </header>

      <div className="flex min-h-0 flex-1 overflow-hidden">
        <aside
          aria-label="Studio sessions"
          className={[
            "flex shrink-0 flex-col border-r border-line/70 bg-panel/70 transition-[width] duration-200",
            collapsed ? "w-14" : "w-1/4 max-w-[280px] min-w-[210px]",
          ].join(" ")}
        >
          <div
            className={[
              "flex items-center border-b border-line/60 px-3 py-3",
              collapsed ? "justify-center" : "justify-between",
            ].join(" ")}
          >
            {!collapsed ? (
              <span className="truncate font-mono text-[9.5px] uppercase tracking-[0.2em] text-muted">
                Studio
              </span>
            ) : null}

            <button
              type="button"
              onClick={() => setCollapsed((prev) => !prev)}
              aria-expanded={!collapsed}
              aria-label={collapsed ? "Open sidebar" : "Fold sidebar"}
              title={collapsed ? "Open sidebar" : "Fold sidebar"}
              className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-transparent text-muted transition hover:border-line hover:bg-raised hover:text-ivory"
            >
              <SidebarToggleIcon collapsed={collapsed} />
            </button>
          </div>

          <nav className="flex flex-col gap-1.5 p-2.5" aria-label="Session types">
            {NAV_ITEMS.map(({ key, label, Icon }) => {
              const active = activeItem === key;
              const creating = creatingItem === key;
              return (
                <button
                  key={key}
                  type="button"
                  disabled={Boolean(creatingItem)}
                  onClick={() => onSelectItem(key)}
                  aria-current={active ? "page" : undefined}
                  aria-label={collapsed ? label : undefined}
                  title={collapsed ? label : undefined}
                  className={[
                    "flex w-full items-center rounded-lg border text-left transition disabled:cursor-wait disabled:opacity-60",
                    collapsed ? "justify-center p-2.5" : "gap-3 px-3.5 py-3",
                    active
                      ? "border-amber/40 bg-raised text-ivory"
                      : "border-transparent text-muted hover:border-line hover:bg-raised/50 hover:text-ivory",
                  ].join(" ")}
                >
                  <span className={active ? "text-amber" : "text-muted"}>
                    <Icon />
                  </span>
                  {!collapsed ? (
                    <span className="truncate text-[13.5px] font-medium">
                      {creating ? "Starting..." : label}
                    </span>
                  ) : null}
                </button>
              );
            })}
          </nav>

          {navError && !collapsed ? (
            <p
              role="alert"
              className="mx-2.5 mt-1 rounded-lg border border-ember/40 bg-ember/10 px-3 py-2 text-[11.5px] text-ember"
            >
              {navError}
            </p>
          ) : null}
        </aside>

        <main className="flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden">
          {topBar}
          {children}
        </main>
      </div>
    </div>
  );
}
