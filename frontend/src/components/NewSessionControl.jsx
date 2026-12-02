import { useState } from "react";
import { createSession, SESSION_STORAGE_KEY } from "../services/sessionApi";
import { createProject } from "../services/projectApi";
import { createBatch } from "../services/batchApi";
import {
  batchStudioRoute,
  navigate,
  projectStudioRoute,
  studioSessionRoute,
} from "../router";

const OPTIONS = [
  {
    type: "query",
    title: "Query Session",
    description: "Image references, generated frames and visual QA.",
    accent: "border-sage/50 text-sage hover:bg-sage/10",
    dot: "bg-sage",
  },
  {
    type: "batch",
    title: "Batch Session",
    description: "Scripts, references and workbooks to deterministic prompts.",
    accent: "border-amber/60 text-amber hover:bg-amber/10",
    dot: "bg-amber",
  },
  {
    type: "project",
    title: "Project Session",
    description: "Screenplay, scene scripts, shot division and prompt workbooks.",
    accent: "border-ember/50 text-ember hover:bg-ember/10",
    dot: "bg-ember",
  },
];

export default function NewSessionControl({
  label = "New Session",
  className = "",
  align = "right",
}) {
  const [open, setOpen] = useState(false);
  const [creating, setCreating] = useState(null);
  const [error, setError] = useState("");

  async function choose(type) {
    if (creating) return;
    setCreating(type);
    setError("");
    try {
      if (type === "query") {
        const session = await createSession();
        window.localStorage.setItem(SESSION_STORAGE_KEY, session.session_id);
        navigate(studioSessionRoute(session.session_id));
      } else if (type === "batch") {
        const batch = await createBatch();
        navigate(batchStudioRoute(batch.batch_id));
      } else {
        const project = await createProject();
        navigate(projectStudioRoute(project.project_id));
      }
      setOpen(false);
    } catch (err) {
      setError(err.message);
    } finally {
      setCreating(null);
    }
  }

  return (
    <div className="relative">
      <button
        type="button"
        onClick={() => {
          setOpen((value) => !value);
          setError("");
        }}
        aria-expanded={open}
        aria-haspopup="true"
        className={className}
      >
        {label}
      </button>

      {open ? (
        <>
          <div
            className="fixed inset-0 z-20"
            aria-hidden="true"
            onClick={() => setOpen(false)}
          />
          <div
            role="group"
            aria-label="Choose session type"
            className={[
              "absolute z-30 mt-2 w-72 rounded-xl border border-line bg-panel p-3 shadow-xl",
              align === "left" ? "left-0" : "right-0",
            ].join(" ")}
          >
            <p className="eyebrow mb-2 px-1">Choose a session type</p>
            <div className="space-y-2">
              {OPTIONS.map((option) => (
                <button
                  key={option.type}
                  type="button"
                  onClick={() => choose(option.type)}
                  disabled={Boolean(creating)}
                  className={[
                    "flex w-full items-start gap-2.5 rounded-lg border px-3 py-2.5 text-left transition disabled:cursor-not-allowed disabled:opacity-60",
                    option.accent,
                  ].join(" ")}
                >
                  <span className={`mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full ${option.dot}`} />
                  <span>
                    <span className="block text-[12.5px] font-semibold">
                      {creating === option.type ? "Creating…" : option.title}
                    </span>
                    <span className="mt-0.5 block text-[11px] leading-relaxed text-muted">
                      {option.description}
                    </span>
                  </span>
                </button>
              ))}
            </div>
            {error ? (
              <p role="alert" className="mt-2 px-1 text-[11.5px] leading-relaxed text-ember">
                {error}
              </p>
            ) : null}
            <button
              type="button"
              onClick={() => setOpen(false)}
              className="mt-2 w-full rounded-lg border border-line px-3 py-1.5 font-mono text-[9px] uppercase tracking-[0.16em] text-muted transition hover:border-amber/50 hover:text-amber"
            >
              Cancel
            </button>
          </div>
        </>
      ) : null}
    </div>
  );
}
