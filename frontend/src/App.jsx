import BatchDetail from "./pages/BatchDetail";
import BatchStudio from "./pages/BatchStudio";
import ChatStudio from "./pages/ChatStudio";
import ProjectDetail from "./pages/ProjectDetail";
import ProjectStudio from "./pages/ProjectStudio";
import QueryDashboard from "./pages/QueryDashboard";
import SessionDetail from "./pages/SessionDetail";
import Workflow from "./pages/Workflow";
import Workspace from "./pages/Workspace";
import SiteHeader from "./components/SiteHeader";
import { matchRoute, navigate, ROUTES, useRoute } from "./router";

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
            onClick={() => navigate(ROUTES.workflow)}
            className="mt-5 rounded-lg border border-line px-4 py-2 font-mono text-[10px] uppercase tracking-[0.16em] text-muted transition hover:border-amber/50 hover:text-amber"
          >
            Back to Workflow
          </button>
        </div>
      </main>
    </div>
  );
}

export default function App() {
  const path = useRoute();
  const route = matchRoute(path);

  switch (route.name) {
    case "dashboard":
      return <QueryDashboard />;
    case "workspace":
      return <Workspace mode="empty" />;
    case "queryDraft":
      return <Workspace mode="queryDraft" />;
    case "workspaceBatch":
      return <Workspace mode="batch" />;
    case "workspaceProject":
      return <Workspace mode="project" />;
    case "querySource":
      return <Workspace mode="querySource" sessionId={route.params.sessionId} />;
    case "queryFiles":
      return <Workspace mode="queryFiles" sessionId={route.params.sessionId} />;
    case "queryCheck":
      return <Workspace mode="queryCheck" sessionId={route.params.sessionId} />;
    case "queryRedo":
      return <Workspace mode="queryRedo" sessionId={route.params.sessionId} />;
    case "queryRecheck":
      return (
        <Workspace
          mode="queryRecheck"
          sessionId={route.params.sessionId}
          promptId={route.params.promptId}
        />
      );
    case "session":
      return <SessionDetail key={route.params.sessionId} sessionId={route.params.sessionId} />;
    case "project":
      return <ProjectDetail key={route.params.projectId} projectId={route.params.projectId} />;
    case "batch":
      return <BatchDetail key={route.params.batchId} batchId={route.params.batchId} />;
    case "batchStudio":
      return <BatchStudio key={route.params.batchId} batchId={route.params.batchId} />;
    case "studio":
      return <ChatStudio key={route.params.sessionId ?? "auto"} sessionId={route.params.sessionId ?? null} />;
    case "projectStudio":
      return <ProjectStudio key={route.params.projectId} projectId={route.params.projectId} />;
    case "workflow":
      return <Workflow />;
    default:
      return <NotFound />;
  }
}
