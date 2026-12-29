import { matchRoute, navigate, ROUTES, useRoute } from "../router";

function FrameMark() {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.5"
      className="h-[18px] w-[18px] text-amber"
      aria-hidden="true"
    >
      <rect x="3" y="3" width="18" height="18" rx="2.5" />
      <path d="M3 9h18M9 9v12" opacity="0.55" />
    </svg>
  );
}

function NavLink({ href, label, active }) {
  return (
    <a
      href={href}
      aria-current={active ? "page" : undefined}
      onClick={(event) => {
        event.preventDefault();
        navigate(href);
      }}
      className={[
        "whitespace-nowrap rounded-full border px-3 py-1.5 font-mono text-[9px] uppercase tracking-[0.16em] transition",
        active
          ? "border-amber/40 bg-amber/10 text-amber"
          : "border-transparent text-muted hover:border-line hover:text-ivory",
      ].join(" ")}
    >
      {label}
    </a>
  );
}

export default function SiteHeader({ right = null }) {
  const path = useRoute();
  const route = matchRoute(path);
  const dashboardActive =
    route.name === "dashboard" ||
    route.name === "session" ||
    route.name === "project" ||
    route.name === "batch";

  return (
    <header className="border-b border-line/70">
      <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-x-4 gap-y-2 px-6 py-4">
        <a
          href={ROUTES.dashboard}
          aria-label="IMG QA dashboard"
          onClick={(event) => {
            event.preventDefault();
            navigate(ROUTES.dashboard);
          }}
          className="flex items-center gap-2.5"
        >
          <FrameMark />
          <span className="whitespace-nowrap text-[13px] font-semibold tracking-[0.08em]">
            IMG QA
          </span>
        </a>

        <nav className="flex items-center gap-1" aria-label="Primary">
          <NavLink href={ROUTES.dashboard} label="Dashboard" active={dashboardActive} />
        </nav>

        {right ? <div className="flex items-center gap-3">{right}</div> : null}
      </div>
    </header>
  );
}
