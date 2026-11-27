import { useEffect, useMemo, useRef, useState } from "react";
import ChatComposer from "../components/ChatComposer";
import ChatMessageBubble from "../components/ChatMessageBubble";
import ContextPanel from "../components/ContextPanel";
import {
  SESSION_STORAGE_KEY,
  createSession,
  deleteSession,
  ensureSession,
  getSession,
  removeImage,
  sendMessage,
  updatePrompt,
  uploadImage,
} from "../services/sessionApi";
import { checkHealth } from "../services/qaApi";

const ACCEPTED_TYPES = ["image/jpeg", "image/png", "image/webp"];
const MAX_BYTES = 10 * 1024 * 1024;

const QUICK_ACTIONS = [
  "Is the character correct?",
  "Why does the background differ?",
  "Is this a close-up or a wider shot?",
  "Can two characters appear in this frame?",
  "What changed from the previous version?",
  "What are the deviations?",
  "Fix my original prompt",
];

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

function Spinner({ className = "h-4 w-4" }) {
  return (
    <svg viewBox="0 0 24 24" className={`${className} animate-spin`} aria-hidden="true">
      <circle cx="12" cy="12" r="9" stroke="currentColor" strokeWidth="2.5" opacity="0.25" fill="none" />
      <path d="M21 12a9 9 0 0 0-9-9" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" fill="none" />
    </svg>
  );
}

function ThinkingBubble() {
  return (
    <div className="flex items-center gap-3 rounded-xl border border-line bg-panel px-4 py-3.5 text-muted">
      <Spinner />
      <span className="font-mono text-[10px] uppercase tracking-[0.16em]">
        Reviewing references and frames…
      </span>
    </div>
  );
}

function ErrorBanner({ message, onDismiss }) {
  if (!message) return null;
  return (
    <div
      role="alert"
      className="mb-3 flex items-start justify-between gap-3 rounded-lg border border-ember/35 bg-ember/[0.07] px-4 py-3 text-[12.5px] leading-relaxed text-ember"
    >
      <span className="flex items-start gap-2.5">
        <span className="mt-1.5 inline-block h-1.5 w-1.5 shrink-0 rounded-full bg-ember" />
        {message}
      </span>
      <button
        type="button"
        onClick={onDismiss}
        className="shrink-0 font-mono text-[10px] uppercase tracking-[0.14em] text-ember/70 transition hover:text-ember"
      >
        Dismiss
      </button>
    </div>
  );
}

function formatSessionStamp(iso) {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleDateString([], { month: "short", day: "numeric" });
}

export default function ChatStudio() {
  const [session, setSession] = useState(null);
  const [booting, setBooting] = useState(true);
  const [bootError, setBootError] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [draft, setDraft] = useState("");
  const [promptDraft, setPromptDraft] = useState("");
  const [promptDirty, setPromptDirty] = useState(false);
  const [savingPrompt, setSavingPrompt] = useState(false);
  const [uploadingRole, setUploadingRole] = useState(null);
  const [pending, setPending] = useState([]);
  const [api, setApi] = useState({ online: null, aiConfigured: false });
  const endRef = useRef(null);

  useEffect(() => {
    let active = true;
    checkHealth().then((status) => {
      if (active) setApi(status);
    });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const loaded = await ensureSession();
        if (!active) return;
        setSession(loaded);
        setPromptDraft(loaded.original_prompt);
        setApi((current) => ({ ...current, online: true }));
      } catch (err) {
        if (active) setBootError(err.message);
      } finally {
        if (active) setBooting(false);
      }
    })();
    return () => {
      active = false;
    };
  }, []);

  const messages = session?.messages ?? [];
  const assetsById = useMemo(
    () => new Map((session?.assets ?? []).map((asset) => [asset.id, asset])),
    [session],
  );

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages.length, busy]);

  const promptReady = Boolean(session?.original_prompt?.trim());
  const interactionLocked = booting || busy || Boolean(uploadingRole) || savingPrompt;

  function validateFile(file) {
    if (!ACCEPTED_TYPES.includes(file.type)) {
      setError("Only JPEG, PNG or WebP images are accepted.");
      return false;
    }
    if (file.size > MAX_BYTES) {
      setError("Image exceeds the 10 MB limit.");
      return false;
    }
    return true;
  }

  async function handleUpload(role, file, replaces) {
    if (!session || !validateFile(file)) return null;
    setError("");
    setUploadingRole(role);
    try {
      const asset = await uploadImage(session.session_id, role, file, replaces ?? undefined);
      setSession((prev) => ({
        ...prev,
        assets: [...prev.assets.filter((item) => item.id !== replaces), asset],
      }));
      return asset;
    } catch (err) {
      setError(err.message);
      return null;
    } finally {
      setUploadingRole(null);
    }
  }

  async function handleRemove(asset) {
    if (!session) return;
    setError("");
    try {
      await removeImage(session.session_id, asset.id);
      setSession((prev) => ({
        ...prev,
        assets: prev.assets.filter((item) => item.id !== asset.id),
      }));
      setPending((prev) => prev.filter((id) => id !== asset.id));
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleAttach(file) {
    const asset = await handleUpload("generated", file, null);
    if (asset) setPending((prev) => [...prev, asset.id]);
  }

  async function savePrompt() {
    if (!session || !promptDraft.trim()) return false;
    setSavingPrompt(true);
    setError("");
    try {
      const next = await updatePrompt(session.session_id, promptDraft.trim());
      setSession(next);
      setPromptDraft(next.original_prompt);
      setPromptDirty(false);
      return true;
    } catch (err) {
      setError(err.message);
      return false;
    } finally {
      setSavingPrompt(false);
    }
  }

  async function handleSend(override) {
    const text = (override ?? draft).trim();
    if (!session || !text || busy) return;
    if (!promptReady && !promptDirty) {
      setError("Add and save the original generation prompt in the context panel first.");
      return;
    }
    if (promptDirty && !(await savePrompt())) return;

    setBusy(true);
    setError("");
    const previousDraft = draft;
    setDraft("");
    const attachmentIds = pending;
    setPending([]);
    try {
      const exchange = await sendMessage(session.session_id, text, attachmentIds);
      setSession((prev) => ({
        ...prev,
        messages: [...prev.messages, exchange.user_message, exchange.assistant_message],
      }));
      setApi((current) => ({ ...current, online: true }));
    } catch (err) {
      setError(err.message);
      setDraft(previousDraft || text);
      setPending(attachmentIds);
    } finally {
      setBusy(false);
    }
  }

  async function handleNewSession() {
    if (busy) return;
    if (
      messages.length &&
      !window.confirm("Start a new production session? The current conversation and uploads will be cleared.")
    ) {
      return;
    }
    setBooting(true);
    setBootError("");
    setError("");
    try {
      if (session) await deleteSession(session.session_id).catch(() => {});
      window.localStorage.removeItem(SESSION_STORAGE_KEY);
      const next = await createSession();
      window.localStorage.setItem(SESSION_STORAGE_KEY, next.session_id);
      setSession(next);
      setPromptDraft("");
      setPromptDirty(false);
      setDraft("");
      setPending([]);
    } catch (err) {
      setBootError(err.message);
    } finally {
      setBooting(false);
    }
  }

  const apiLabel =
    api.online === null
      ? "Checking API"
      : !api.online
        ? "API offline"
        : api.aiConfigured
          ? "API online"
          : "API online · key missing";
  const apiDot =
    api.online === null
      ? "bg-muted/40"
      : !api.online
        ? "bg-ember"
        : api.aiConfigured
          ? "bg-sage"
          : "bg-amber";

  return (
    <div className="min-h-screen">
      <header className="border-b border-line/70">
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-3 px-6 py-4">
          <div className="flex items-center gap-2.5">
            <FrameMark />
            <span className="whitespace-nowrap text-[13px] font-semibold tracking-[0.08em]">
              IMG QA
            </span>
            <span className="hidden text-line sm:inline">/</span>
            <span className="hidden whitespace-nowrap font-mono text-[10px] uppercase tracking-[0.18em] text-muted sm:inline">
              Conversation Studio
            </span>
          </div>
          <div className="flex items-center gap-4">
            <span className="hidden items-center gap-2 whitespace-nowrap font-mono text-[9px] uppercase tracking-[0.16em] text-muted sm:flex">
              <span className={["h-1.5 w-1.5 rounded-full", apiDot].join(" ")} />
              {apiLabel}
            </span>
            <button
              type="button"
              onClick={handleNewSession}
              disabled={booting || busy}
              className="whitespace-nowrap rounded-lg border border-line px-3 py-1.5 font-mono text-[9px] uppercase tracking-[0.16em] text-muted transition hover:border-amber/50 hover:text-amber disabled:cursor-not-allowed disabled:opacity-50"
            >
              New session
            </button>
          </div>
        </div>
      </header>

      {booting ? (
        <main className="mx-auto flex min-h-[60vh] max-w-6xl items-center justify-center px-6">
          <div className="flex items-center gap-3 text-muted">
            <Spinner />
            <span className="font-mono text-[10px] uppercase tracking-[0.18em]">
              Opening production session…
            </span>
          </div>
        </main>
      ) : bootError ? (
        <main className="mx-auto flex min-h-[60vh] max-w-6xl items-center justify-center px-6">
          <div className="max-w-md rounded-xl border border-ember/35 bg-ember/[0.06] px-5 py-5 text-center">
            <p className="text-[13px] leading-relaxed text-ember">{bootError}</p>
            <button
              type="button"
              onClick={() => window.location.reload()}
              className="mt-4 rounded-lg border border-ember/50 px-4 py-2 font-mono text-[10px] uppercase tracking-[0.16em] text-ember transition hover:bg-ember/10"
            >
              Retry
            </button>
          </div>
        </main>
      ) : session ? (
        <main className="mx-auto grid max-w-6xl gap-6 px-6 pb-24 pt-8 lg:grid-cols-[330px_minmax(0,1fr)]">
          <aside className="lg:sticky lg:top-6 lg:self-start">
            <div className="mb-3 flex items-center justify-between">
              <p className="eyebrow">Production context</p>
              <span className="font-mono text-[9px] uppercase tracking-[0.14em] text-muted/60">
                {session.session_id.slice(0, 6)} · {formatSessionStamp(session.created_at)}
              </span>
            </div>
            <ContextPanel
              sessionId={session.session_id}
              assets={session.assets}
              promptDraft={promptDraft}
              promptDirty={promptDirty}
              savingPrompt={savingPrompt}
              uploadingRole={uploadingRole}
              disabled={busy}
              onPromptChange={(value) => {
                setPromptDraft(value);
                setPromptDirty(value !== session.original_prompt);
              }}
              onSavePrompt={savePrompt}
              onUpload={handleUpload}
              onRemove={handleRemove}
            />
          </aside>

          <section className="flex min-h-[70vh] flex-col">
            <div className="mb-4 flex flex-wrap items-baseline justify-between gap-2 border-b border-line/70 pb-4">
              <div>
                <h1 className="font-display text-[28px] leading-none text-ivory">
                  Production conversation
                </h1>
                <p className="mt-2 text-[12px] leading-relaxed text-muted">
                  Ask about character consistency, environment continuity, framing and
                  deviations. References stay loaded for follow-ups.
                </p>
              </div>
              <span className="font-mono text-[9px] uppercase tracking-[0.14em] text-muted/60">
                {session.assets.length} images · {messages.length} messages
              </span>
            </div>

            <div className="flex-1 space-y-5">
              {messages.length === 0 ? (
                <div className="rounded-xl border border-line bg-panel/60 px-5 py-6">
                  <p className="eyebrow mb-2">Start with a question</p>
                  <p className="max-w-xl text-[13px] leading-relaxed text-ivory/80">
                    Upload your character, environment and mastershot references, add the
                    original prompt and a generated frame, then ask anything about this
                    production. IMG QA answers using this session only.
                  </p>
                  <div className="mt-4 flex flex-wrap gap-2">
                    {QUICK_ACTIONS.map((action) => (
                      <button
                        key={action}
                        type="button"
                        disabled={!promptReady && !promptDraft.trim()}
                        onClick={() => setDraft(action)}
                        className="rounded-full border border-line px-3 py-1.5 text-[11.5px] text-muted transition hover:border-amber/50 hover:text-ivory disabled:cursor-not-allowed disabled:opacity-50"
                      >
                        {action}
                      </button>
                    ))}
                  </div>
                  {!promptReady ? (
                    <p className="mt-3 font-mono text-[9px] uppercase tracking-[0.14em] text-amber/80">
                      Add and save the original prompt to unlock questions
                    </p>
                  ) : null}
                </div>
              ) : (
                messages.map((message) => (
                  <ChatMessageBubble
                    key={message.id}
                    message={message}
                    sessionId={session.session_id}
                    assetsById={assetsById}
                  />
                ))
              )}
              {busy ? (
                <div className="animate-[fadeup_300ms_ease-out]">
                  <div className="mb-1.5 font-mono text-[9px] uppercase tracking-[0.16em] text-muted/70">
                    IMG QA
                  </div>
                  <ThinkingBubble />
                </div>
              ) : null}
              <div ref={endRef} />
            </div>

            <div className="mt-4">
              <ErrorBanner message={error} onDismiss={() => setError("")} />
              <ChatComposer
                value={draft}
                onChange={setDraft}
                onSend={() => handleSend()}
                onAttach={handleAttach}
                onDetach={(assetId) =>
                  setPending((prev) => prev.filter((id) => id !== assetId))
                }
                attachments={pending.map((id) => assetsById.get(id)).filter(Boolean)}
                busy={busy}
                disabled={interactionLocked || (!promptReady && !promptDraft.trim())}
                needsPrompt={!promptReady && !promptDraft.trim()}
                attaching={uploadingRole === "generated"}
              />
            </div>
          </section>
        </main>
      ) : null}

      <footer className="border-t border-line/70">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-2 px-6 py-5 font-mono text-[9px] uppercase tracking-[0.16em] text-muted/60">
          <span>IMG QA · Conversational production supervisor</span>
          <span>Gemini multimodal · v0.3</span>
        </div>
      </footer>
    </div>
  );
}
