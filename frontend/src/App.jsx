import { useEffect, useState } from "react";
import SiteHeader from "./components/SiteHeader";
import WorkspaceShell from "./features/query/WorkspaceShell";
import BatchDetail from "./pages/BatchDetail";
import BatchStudio from "./pages/BatchStudio";
import ChatStudio from "./pages/ChatStudio";
import ProjectDetail from "./pages/ProjectDetail";
import ProjectStudio from "./pages/ProjectStudio";
import QueryDashboard from "./pages/QueryDashboard";
import SessionDetail from "./pages/SessionDetail";
import Workspace from "./pages/Workspace";
import {
  batchStudioRoute,
  matchRoute,
  navigate,
  projectStudioRoute,
  ROUTES,
  useRoute,
} from "./router";
import { createBatch } from "./services/batchApi";
import { createProject } from "./services/projectApi";

function RedirectSync({ to }) {
  useEffect(() => {
    if (window.location.pathname !== to) {
      window.history.replaceState({}, "", to);
    }
  }, [to]);
  return null;
}

function NotFound() {
  return (
    <div className="min-h-screen">
      <SiteHeader />
      <main className="mx-auto flex min-h-[60vh] max-w-6xl items-center justify-center px-6">
        <div className="max-w-md text-center">
          <p className="eyebrow mb-3">404</p>
          <h1 className="font-display text-[32px] text-ivory">Page not found</h1>
          <p className="mt-2 text-[13px] leading-relaxed text-muted">
            That route does not exist in IMG QA.
          </p>
          <button
            type="button"
            onClick={() => navigate(ROUTES.dashboard)}
            className="mt-5 rounded-lg border border-line px-4 py-2 font-mono text-[10px] uppercase tracking-[0.16em] text-muted transition hover:border-amber/50 hover:text-amber"
          >
            Back to Dashboard
          </button>
        </div>
      </main>
    </div>
  );
}

function StudioFrame({ activeItem, children }) {
  const [creatingItem, setCreatingItem] = useState(null);
  const [navError, setNavError] = useState("");

  async function handleSelectItem(key) {
    if (key === activeItem || creatingItem) return;
    setNavError("");

    if (key === "query") {
      navigate(ROUTES.studioQuery);
      return;
    }

    setCreatingItem(key);
    try {
      if (key === "batch") {
        const batch = await createBatch();
        navigate(batchStudioRoute(batch.batch_id));
      } else if (key === "project") {
        const project = await createProject();
        navigate(projectStudioRoute(project.project_id));
      }
    } catch (err) {
      setNavError(err?.message || "Could not start a new session.");
    } finally {
      setCreatingItem(null);
    }
  }

  return (
    <WorkspaceShell
      activeItem={activeItem}
      onSelectItem={handleSelectItem}
      creatingItem={creatingItem}
      navError={navError}
    >
      <div className="relative min-h-0 flex-1 overflow-y-auto">{children}</div>
    </WorkspaceShell>
  );
}

export default function App() {
  const path = useRoute();
  const rawRoute = matchRoute(path);
  const redirectTarget = rawRoute.name === "redirect" ? rawRoute.params.to : null;
  const route = redirectTarget ? matchRoute(redirectTarget) : rawRoute;

  let page = null;
  switch (route.name) {
    case "dashboard":
      page = <QueryDashboard />;
      break;
    case "queryDraft":
      page = <Workspace mode="queryDraft" />;
      break;
    case "querySource":
      page = <Workspace mode="querySource" sessionId={route.params.sessionId} />;
      break;
    case "queryFiles":
      page = <Workspace mode="queryFiles" sessionId={route.params.sessionId} />;
      break;
    case "queryCheck":
      page = <Workspace mode="queryCheck" sessionId={route.params.sessionId} />;
      break;
    case "queryRedo":
      page = <Workspace mode="queryRedo" sessionId={route.params.sessionId} />;
      break;
    case "queryRecheck":
      page = (
        <Workspace
          mode="queryRecheck"
          sessionId={route.params.sessionId}
          promptId={route.params.promptId}
        />
      );
      break;
    case "batchStudio":
      page = (
        <StudioFrame activeItem="batch">
          <BatchStudio key={route.params.batchId} batchId={route.params.batchId} embedded />
        </StudioFrame>
      );
      break;
    case "projectStudio":
      page = (
        <StudioFrame activeItem="project">
          <ProjectStudio key={route.params.projectId} projectId={route.params.projectId} embedded />
        </StudioFrame>
      );
      break;
    case "chatStudio":
      page = (
        <StudioFrame activeItem="chat">
          <ChatStudio
            key={route.params.sessionId ?? "auto"}
            sessionId={route.params.sessionId ?? null}
            embedded
          />
        </StudioFrame>
      );
      break;
    case "session":
      page = <SessionDetail key={route.params.sessionId} sessionId={route.params.sessionId} />;
      break;
    case "project":
      page = <ProjectDetail key={route.params.projectId} projectId={route.params.projectId} />;
      break;
    case "batch":
      page = <BatchDetail key={route.params.batchId} batchId={route.params.batchId} />;
      break;
    default:
      page = <NotFound />;
      break;
  }

  return (
    <>
      {redirectTarget ? <RedirectSync to={redirectTarget} /> : null}
      {page}
    </>
  );
}
