import { useEffect, useState } from "react";

export const ROUTES = {
  workflow: "/",
  dashboard: "/dashboard",
  studio: "/studio",
};

export function dashboardSessionRoute(sessionId) {
  return `${ROUTES.dashboard}/${encodeURIComponent(sessionId)}`;
}

export function studioSessionRoute(sessionId) {
  return `${ROUTES.studio}/${encodeURIComponent(sessionId)}`;
}

export function matchRoute(path) {
  const clean = path.length > 1 ? path.replace(/\/+$/, "") : path;

  if (clean === ROUTES.workflow) return { name: "workflow", params: {} };
  if (clean === ROUTES.dashboard) return { name: "dashboard", params: {} };
  if (clean === ROUTES.studio) return { name: "studio", params: {} };

  const detail = clean.match(/^\/dashboard\/([^/]+)$/);
  if (detail) {
    return { name: "session", params: { sessionId: decodeURIComponent(detail[1]) } };
  }

  const studio = clean.match(/^\/studio\/([^/]+)$/);
  if (studio) {
    return { name: "studio", params: { sessionId: decodeURIComponent(studio[1]) } };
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
