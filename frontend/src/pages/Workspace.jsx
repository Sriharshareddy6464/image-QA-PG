import { useEffect, useState } from "react";
import QueryFilesView from "../features/query/QueryFilesView";
import QuerySourceView from "../features/query/QuerySourceView";
import WorkspaceShell from "../features/query/WorkspaceShell";
import {
  navigate,
  queryFilesRoute,
  querySourceRoute,
  ROUTES,
} from "../router";
import {
  addMasterShots,
  addShots,
  createSession,
  getSession,
  removeFile,
  renameSession,
  setShotSheet,
  subscribe,
} from "../services/queryStore";

export default function Workspace({ mode, sessionId = null }) {
  const [session, setSession] = useState(() =>
    sessionId ? getSession(sessionId) : null,
  );

  useEffect(() => {
    if (!sessionId) {
      setSession(null);
      return undefined;
    }
    setSession(getSession(sessionId));
    return subscribe(() => {
      setSession(getSession(sessionId));
    });
  }, [sessionId]);

  const activeItem =
    mode === "querySource" || mode === "queryFiles"
      ? "query"
      : mode === "batch"
        ? "batch"
        : mode === "project"
          ? "project"
          : null;

  function handleSelectItem(key) {
    if (key === "query") {
      if (mode === "querySource" || mode === "queryFiles") return;
      const created = createSession({ type: "query" });
      navigate(querySourceRoute(created.id));
      return;
    }
    if (key === "batch") {
      navigate(ROUTES.workspaceBatch);
      return;
    }
    if (key === "project") {
      navigate(ROUTES.workspaceProject);
    }
  }

  function renderMissingSession() {
    return (
      <div className="flex flex-1 flex-col items-center justify-center gap-4 px-8 text-center">
        <p className="font-display text-[28px] text-ivory">Session not found</p>
        <p className="max-w-md text-[13.5px] text-muted">
          This in-memory session is no longer available. Start a new query session or return to
          the dashboard.
        </p>
        <div className="flex items-center gap-3 pt-1">
          <button
            type="button"
            onClick={() => {
              const created = createSession({ type: "query" });
              navigate(querySourceRoute(created.id));
            }}
            className="rounded-lg bg-amber px-4 py-2 text-[13px] font-semibold text-ink transition hover:bg-amber-soft"
          >
            New query session
          </button>
          <button
            type="button"
            onClick={() => navigate(ROUTES.dashboard)}
            className="rounded-lg border border-line px-4 py-2 font-mono text-[10px] uppercase tracking-[0.16em] text-muted transition hover:border-ivory/40 hover:text-ivory"
          >
            Dashboard
          </button>
        </div>
      </div>
    );
  }

  let content = null;

  if (mode === "empty") {
    content = <div className="flex-1" />;
  } else if (mode === "batch" || mode === "project") {
    content = (
      <div className="flex flex-1 items-center justify-center px-8">
        <p className="text-[15px] text-muted">Not built yet</p>
      </div>
    );
  } else if (!session) {
    content = renderMissingSession();
  } else if (mode === "querySource") {
    content = (
      <QuerySourceView
        key={session.id}
        session={session}
        onRename={(title) => renameSession(session.id, title)}
        onAddMasterShots={(files) => addMasterShots(session.id, files)}
        onSetShotSheet={(files) => setShotSheet(session.id, files)}
        onRemoveFile={(fileId) => removeFile(session.id, fileId)}
        onContinue={() => navigate(queryFilesRoute(session.id))}
      />
    );
  } else if (mode === "queryFiles") {
    content = (
      <QueryFilesView
        key={session.id}
        session={session}
        onRename={(title) => renameSession(session.id, title)}
        onBackToSource={() => navigate(querySourceRoute(session.id))}
        onAddShots={(files) => addShots(session.id, files)}
        onRemoveFile={(fileId) => removeFile(session.id, fileId)}
      />
    );
  }

  return (
    <WorkspaceShell activeItem={activeItem} onSelectItem={handleSelectItem}>
      {content}
    </WorkspaceShell>
  );
}
