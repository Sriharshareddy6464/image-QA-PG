import { useEffect, useState } from "react";

export const ROUTES = {
  workflow: "/",
  dashboard: "/dashboard",
  workspace: "/workspace",
  workspaceQuery: "/workspace/query",
  workspaceBatch: "/workspace/batch",
  workspaceProject: "/workspace/project",
  studio: "/studio",
};

export function querySourceRoute(sessionId) {
  return `${ROUTES.workspace}/query/${encodeURIComponent(sessionId)}`;
}

export function queryFilesRoute(sessionId) {
  return `${ROUTES.workspace}/query/${encodeURIComponent(sessionId)}/files`;
}

export function queryCheckRoute(sessionId) {
  return `${ROUTES.workspace}/query/${encodeURIComponent(sessionId)}/check`;
}

export function queryRedoRoute(sessionId) {
  return `${ROUTES.workspace}/query/${encodeURIComponent(sessionId)}/redo`;
}

export function queryRecheckRoute(sessionId, promptId) {
  return `${ROUTES.workspace}/query/${encodeURIComponent(sessionId)}/redo/${encodeURIComponent(promptId)}`;
}

export function dashboardSessionRoute(sessionId) {
  return `${ROUTES.dashboard}/${encodeURIComponent(sessionId)}`;
}

export function dashboardQueryRoute(sessionId) {
  return `${ROUTES.dashboard}/query/${encodeURIComponent(sessionId)}`;
}

export function dashboardProjectRoute(projectId) {
  return `${ROUTES.dashboard}/project/${encodeURIComponent(projectId)}`;
}

export function dashboardBatchRoute(batchId) {
  return `${ROUTES.dashboard}/batch/${encodeURIComponent(batchId)}`;
}

export function batchStudioRoute(batchId) {
  return `/batches/${encodeURIComponent(batchId)}`;
}

export function studioSessionRoute(sessionId) {
  return `${ROUTES.studio}/${encodeURIComponent(sessionId)}`;
}

export function projectStudioRoute(projectId) {
  return `/projects/${encodeURIComponent(projectId)}`;
}

export function matchRoute(path) {
  const clean = path.length > 1 ? path.replace(/\/+$/, "") : path;

  if (clean === ROUTES.workflow) return { name: "workflow", params: {} };
  if (clean === ROUTES.dashboard) return { name: "dashboard", params: {} };
  if (clean === ROUTES.workspace) return { name: "workspace", params: {} };
  if (clean === ROUTES.workspaceQuery) return { name: "queryDraft", params: {} };
  if (clean === ROUTES.workspaceBatch) return { name: "workspaceBatch", params: {} };
  if (clean === ROUTES.workspaceProject) return { name: "workspaceProject", params: {} };
  if (clean === ROUTES.studio) return { name: "studio", params: {} };

  const queryRecheck = clean.match(/^\/workspace\/query\/([^/]+)\/redo\/([^/]+)$/);
  if (queryRecheck) {
    return {
      name: "queryRecheck",
      params: {
        sessionId: decodeURIComponent(queryRecheck[1]),
        promptId: decodeURIComponent(queryRecheck[2]),
      },
    };
  }

  const queryRedo = clean.match(/^\/workspace\/query\/([^/]+)\/redo$/);
  if (queryRedo) {
    return { name: "queryRedo", params: { sessionId: decodeURIComponent(queryRedo[1]) } };
  }

  const queryCheck = clean.match(/^\/workspace\/query\/([^/]+)\/check$/);
  if (queryCheck) {
    return { name: "queryCheck", params: { sessionId: decodeURIComponent(queryCheck[1]) } };
  }

  const queryFiles = clean.match(/^\/workspace\/query\/([^/]+)\/files$/);
  if (queryFiles) {
    return { name: "queryFiles", params: { sessionId: decodeURIComponent(queryFiles[1]) } };
  }

  const querySource = clean.match(/^\/workspace\/query\/([^/]+)$/);
  if (querySource) {
    return { name: "querySource", params: { sessionId: decodeURIComponent(querySource[1]) } };
  }

  const query = clean.match(/^\/dashboard\/query\/([^/]+)$/);
  if (query) {
    return { name: "session", params: { sessionId: decodeURIComponent(query[1]) } };
  }

  const project = clean.match(/^\/dashboard\/project\/([^/]+)$/);
  if (project) {
    return { name: "project", params: { projectId: decodeURIComponent(project[1]) } };
  }

  const batch = clean.match(/^\/dashboard\/batch\/([^/]+)$/);
  if (batch) {
    return { name: "batch", params: { batchId: decodeURIComponent(batch[1]) } };
  }

  const batchStudio = clean.match(/^\/batches\/([^/]+)$/);
  if (batchStudio) {
    return { name: "batchStudio", params: { batchId: decodeURIComponent(batchStudio[1]) } };
  }

  const detail = clean.match(/^\/dashboard\/([^/]+)$/);
  if (detail) {
    return { name: "session", params: { sessionId: decodeURIComponent(detail[1]) } };
  }

  const studio = clean.match(/^\/studio\/([^/]+)$/);
  if (studio) {
    return { name: "studio", params: { sessionId: decodeURIComponent(studio[1]) } };
  }

  const projectStudio = clean.match(/^\/projects\/([^/]+)$/);
  if (projectStudio) {
    return { name: "projectStudio", params: { projectId: decodeURIComponent(projectStudio[1]) } };
  }

  return { name: "notfound", params: {} };
}

export function navigate(path) {
  if (window.location.pathname !== path) {
    window.history.pushState({}, "", path);
  }
  window.dispatchEvent(new PopStateEvent("popstate"));
}

export function replaceRoute(path) {
  if (window.location.pathname !== path) {
    window.history.replaceState({}, "", path);
  }
  window.dispatchEvent(new PopStateEvent("popstate"));
}

export function useRoute() {
  const [path, setPath] = useState(window.location.pathname);

  useEffect(() => {
    const update = () => setPath(window.location.pathname);
    window.addEventListener("popstate", update);
    return () => window.removeEventListener("popstate", update);
  }, []);

  return path;
}
