import { useEffect, useId, useRef, useState } from "react";

export default function SessionTitleEditor({ title, onRename }) {
  const inputId = useId();
  const errorId = useId();
  const inputRef = useRef(null);
  const renameButtonRef = useRef(null);

  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(title);
  const [error, setError] = useState("");
  const shouldReturnFocusRef = useRef(false);

  useEffect(() => {
    if (!editing) {
      setDraft(title);
      if (shouldReturnFocusRef.current) {
        shouldReturnFocusRef.current = false;
        renameButtonRef.current?.focus();
      }
    }
  }, [title, editing]);

  useEffect(() => {
    if (editing) {
      inputRef.current?.focus();
      inputRef.current?.select();
    }
  }, [editing]);

  function startEditing() {
    setDraft(title);
    setError("");
    setEditing(true);
  }

  function cancelEditing() {
    setDraft(title);
    setError("");
    shouldReturnFocusRef.current = true;
    setEditing(false);
  }

  function commitSave(event) {
    if (event) event.preventDefault();
    const trimmed = draft.trim();
    if (!trimmed) {
      setError("Title cannot be empty.");
      inputRef.current?.focus();
      return;
    }
    try {
      onRename(trimmed);
      setError("");
      shouldReturnFocusRef.current = true;
      setEditing(false);
    } catch (err) {
      setError(err?.message || "Title cannot be empty.");
      inputRef.current?.focus();
    }
  }

  function handleKeyDown(event) {
    if (event.key === "Escape") {
      event.preventDefault();
      cancelEditing();
    }
  }

  if (editing) {
    return (
      <form onSubmit={commitSave} className="flex min-w-0 flex-1 flex-wrap items-center gap-2">
        <label htmlFor={inputId} className="sr-only">
          Session title
        </label>
        <input
          ref={inputRef}
          id={inputId}
          type="text"
          value={draft}
          onChange={(event) => {
            setDraft(event.target.value);
            if (error) setError("");
          }}
          onKeyDown={handleKeyDown}
          aria-invalid={error ? "true" : undefined}
          aria-describedby={error ? errorId : undefined}
          className="min-w-[220px] max-w-md flex-1 rounded-lg border border-amber/60 bg-raised px-3 py-1.5 text-[15px] text-ivory focus:border-amber focus:outline-none"
        />
        <button
          type="submit"
          className="rounded-lg bg-amber px-3 py-1.5 font-mono text-[10px] uppercase tracking-[0.14em] text-ink transition hover:bg-amber-soft"
        >
          Save
        </button>
        <button
          type="button"
          onClick={cancelEditing}
          className="rounded-lg border border-line px-3 py-1.5 font-mono text-[10px] uppercase tracking-[0.14em] text-muted transition hover:border-ivory/40 hover:text-ivory"
        >
          Cancel
        </button>
        {error ? (
          <p id={errorId} role="alert" className="w-full text-[12px] text-ember">
            {error}
          </p>
        ) : null}
      </form>
    );
  }

  return (
    <div className="flex min-w-0 flex-1 items-center gap-3">
      <h2 className="min-w-0 truncate font-display text-[26px] leading-tight text-ivory">
        {title}
      </h2>
      <button
        ref={renameButtonRef}
        type="button"
        onClick={startEditing}
        className="shrink-0 rounded-lg border border-line px-2.5 py-1 font-mono text-[9.5px] uppercase tracking-[0.16em] text-muted transition hover:border-amber/50 hover:text-amber"
      >
        Rename
      </button>
    </div>
  );
}
