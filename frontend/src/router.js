import { useEffect, useState } from "react";

export const ROUTES = {
  dashboard: "/",
  studio: "/studio",
  studioQuery: "/studio/query",
  studioChat: "/studio/chat",
  // Legacy constants kept for reference
  workflow: "/",
  workspace: "/",
  workspaceQuery: "/studio/query",
  workspaceBatch: "/",
  workspaceProject: "/",
};

export function querySourceRoute(sessionId) {
  return `${ROUTES.studioQuery}/${encodeURIComponent(sessionId)}`;
}

export function queryFilesRoute(sessionId) {
  return `${ROUTES.studioQuery}/${encodeURIComponent(sessionId)}/files`;
}

export function queryCheckRoute(sessionId) {
  return `${ROUTES.studioQuery}/${encodeURIComponent(sessionId)}/check`;
}

export function queryRedoRoute(sessionId) {
  return `${ROUTES.studioQuery}/${encodeURIComponent(sessionId)}/redo`;
}

export function queryRecheckRoute(sessionId, promptId) {
  return `${ROUTES.studioQuery}/${encodeURIComponent(sessionId)}/redo/${encodeURIComponent(promptId)}`;
}

export function batchStudioRoute(batchId) {
  return `/studio/batch/${encodeURIComponent(batchId)}`;
}

export function projectStudioRoute(projectId) {
  return `/studio/project/${encodeURIComponent(projectId)}`;
}

export function studioSessionRoute(sessionId) {
  return `/studio/chat/${encodeURIComponent(sessionId)}`;
}

export function dashboardSessionRoute(sessionId) {
  return studioSessionRoute(sessionId);
}

export function dashboardQueryRoute(sessionId) {
  return `/dashboard/query/${encodeURIComponent(sessionId)}`;
}

export function dashboardProjectRoute(projectId) {
  return `/dashboard/project/${encodeURIComponent(projectId)}`;
}

export function dashboardBatchRoute(batchId) {
  return `/dashboard/batch/${encodeURIComponent(batchId)}`;
}

export function matchRoute(path) {
  const clean = path.length > 1 ? path.replace(/\/+$/, "") : path;

  // Canonical home: Dashboard
  if (clean === "/") return { name: "dashboard", params: {} };

  // Legacy /dashboard and /workspace redirects
  if (clean === "/dashboard") return { name: "redirect", params: { to: "/" } };
  if (clean === "/workspace") return { name: "redirect", params: { to: "/" } };
  if (clean === "/workspace/query") return { name: "redirect", params: { to: "/studio/query" } };
  if (clean === "/workspace/batch") return { name: "redirect", params: { to: "/" } };
  if (clean === "/workspace/project") return { name: "redirect", params: { to: "/" } };

  // Canonical Studio Query routes
  if (clean === "/studio/query") return { name: "queryDraft", params: {} };

  const studioQueryRecheck = clean.match(/^\/studio\/query\/([^/]+)\/redo\/([^/]+)$/);
  if (studioQueryRecheck) {
    return {
      name: "queryRecheck",
      params: {
        sessionId: decodeURIComponent(studioQueryRecheck[1]),
        promptId: decodeURIComponent(studioQueryRecheck[2]),
      },
    };
  }

  const studioQueryRedo = clean.match(/^\/studio\/query\/([^/]+)\/redo$/);
  if (studioQueryRedo) {
    return { name: "queryRedo", params: { sessionId: decodeURIComponent(studioQueryRedo[1]) } };
  }

  const studioQueryCheck = clean.match(/^\/studio\/query\/([^/]+)\/check$/);
  if (studioQueryCheck) {
    return { name: "queryCheck", params: { sessionId: decodeURIComponent(studioQueryCheck[1]) } };
  }

  const studioQueryFiles = clean.match(/^\/studio\/query\/([^/]+)\/files$/);
  if (studioQueryFiles) {
    return { name: "queryFiles", params: { sessionId: decodeURIComponent(studioQueryFiles[1]) } };
  }

  const studioQuerySource = clean.match(/^\/studio\/query\/([^/]+)$/);
  if (studioQuerySource) {
    return { name: "querySource", params: { sessionId: decodeURIComponent(studioQuerySource[1]) } };
  }

  // Canonical Studio Batch / Project / Old chat routes
  if (clean === "/studio/batch" || clean === "/studio/project") {
    return { name: "redirect", params: { to: "/" } };
  }

  const studioBatch = clean.match(/^\/studio\/batch\/([^/]+)$/);
  if (studioBatch) {
    return { name: "batchStudio", params: { batchId: decodeURIComponent(studioBatch[1]) } };
  }

  const studioProject = clean.match(/^\/studio\/project\/([^/]+)$/);
  if (studioProject) {
    return { name: "projectStudio", params: { projectId: decodeURIComponent(studioProject[1]) } };
  }

  if (clean === "/studio/chat") return { name: "chatStudio", params: {} };

  const studioChat = clean.match(/^\/studio\/chat\/([^/]+)$/);
  if (studioChat) {
    return { name: "chatStudio", params: { sessionId: decodeURIComponent(studioChat[1]) } };
  }

  // Legacy /workspace/query/* redirects -> /studio/query/*
  const legacyQueryRecheck = clean.match(/^\/workspace\/query\/([^/]+)\/redo\/([^/]+)$/);
  if (legacyQueryRecheck) {
    return {
      name: "redirect",
      params: {
        to: queryRecheckRoute(
          decodeURIComponent(legacyQueryRecheck[1]),
          decodeURIComponent(legacyQueryRecheck[2]),
        ),
      },
    };
  }

  const legacyQueryRedo = clean.match(/^\/workspace\/query\/([^/]+)\/redo$/);
  if (legacyQueryRedo) {
    return {
      name: "redirect",
      params: { to: queryRedoRoute(decodeURIComponent(legacyQueryRedo[1])) },
    };
  }

  const legacyQueryCheck = clean.match(/^\/workspace\/query\/([^/]+)\/check$/);
  if (legacyQueryCheck) {
    return {
      name: "redirect",
      params: { to: queryCheckRoute(decodeURIComponent(legacyQueryCheck[1])) },
    };
  }

  const legacyQueryFiles = clean.match(/^\/workspace\/query\/([^/]+)\/files$/);
  if (legacyQueryFiles) {
    return {
      name: "redirect",
      params: { to: queryFilesRoute(decodeURIComponent(legacyQueryFiles[1])) },
    };
  }

  const legacyQuerySource = clean.match(/^\/workspace\/query\/([^/]+)$/);
  if (legacyQuerySource) {
    return {
      name: "redirect",
      params: { to: querySourceRoute(decodeURIComponent(legacyQuerySource[1])) },
    };
  }

  // Legacy /batches/{id}, /projects/{id}, /studio, /studio/{id} redirects
  const legacyBatchStudio = clean.match(/^\/batches\/([^/]+)$/);
  if (legacyBatchStudio) {
    return {
      name: "redirect",
      params: { to: batchStudioRoute(decodeURIComponent(legacyBatchStudio[1])) },
    };
  }

  const legacyProjectStudio = clean.match(/^\/projects\/([^/]+)$/);
  if (legacyProjectStudio) {
    return {
      name: "redirect",
      params: { to: projectStudioRoute(decodeURIComponent(legacyProjectStudio[1])) },
    };
  }

  if (clean === "/studio") return { name: "redirect", params: { to: "/studio/chat" } };

  const legacyStudio = clean.match(/^\/studio\/([^/]+)$/);
  if (legacyStudio) {
    return {
      name: "redirect",
      params: { to: studioSessionRoute(decodeURIComponent(legacyStudio[1])) },
    };
  }

  // Legacy /dashboard/* detail routes (still work so nothing saved is lost)
  const queryDetail = clean.match(/^\/dashboard\/query\/([^/]+)$/);
  if (queryDetail) {
    return { name: "session", params: { sessionId: decodeURIComponent(queryDetail[1]) } };
  }

  const projectDetail = clean.match(/^\/dashboard\/project\/([^/]+)$/);
  if (projectDetail) {
    return { name: "project", params: { projectId: decodeURIComponent(projectDetail[1]) } };
  }

  const batchDetail = clean.match(/^\/dashboard\/batch\/([^/]+)$/);
  if (batchDetail) {
    return { name: "batch", params: { batchId: decodeURIComponent(batchDetail[1]) } };
  }

  const detail = clean.match(/^\/dashboard\/([^/]+)$/);
  if (detail) {
    return { name: "session", params: { sessionId: decodeURIComponent(detail[1]) } };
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

export function resolveRedirectTarget(path) {
  const matched = matchRoute(path);
  return matched.name === "redirect" ? matched.params.to : null;
}

export function useRoute() {
  const [path, setPath] = useState(() => {
    const current = window.location.pathname;
    const target = resolveRedirectTarget(current);
    if (target && current !== target) {
      window.history.replaceState({}, "", target);
      return target;
    }
    return current;
  });

  useEffect(() => {
    const update = () => {
      const current = window.location.pathname;
      const target = resolveRedirectTarget(current);
      if (target && current !== target) {
        window.history.replaceState({}, "", target);
        setPath(target);
        return;
      }
      setPath(current);
    };
    window.addEventListener("popstate", update);
    update();
    return () => window.removeEventListener("popstate", update);
  }, []);

  return path;
}
