import { useId, useRef, useState } from "react";
import SessionTitleEditor from "./SessionTitleEditor";
import { formatRejectedMessage, IMAGE_ACCEPT } from "./fileValidation";

function CloseIcon() {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.75"
      className="h-3.5 w-3.5"
      aria-hidden="true"
    >
      <path d="M6 6l12 12M18 6L6 18" strokeLinecap="round" />
    </svg>
  );
}

function BackIcon() {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.5"
      className="h-3.5 w-3.5"
      aria-hidden="true"
    >
      <path d="M19 12H5M11 6l-6 6 6 6" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

export default function QueryFilesView({
  session,
  onRename,
  onBackToSource,
  onAddShots,
  onRemoveFile,
}) {
  const uploadInputId = useId();
  const chatInputId = useId();
  const uploadInputRef = useRef(null);

  const [dragging, setDragging] = useState(false);
  const [uploadError, setUploadError] = useState("");
  const [chatText, setChatText] = useState("");
  const [chatNote, setChatNote] = useState("");

  function handleShotFiles(fileList) {
    if (!fileList || fileList.length === 0) return;
    const result = onAddShots(fileList);
    if (result.rejected.length > 0) {
      setUploadError(formatRejectedMessage(result.rejected, "image"));
    } else {
      setUploadError("");
    }
  }

  function handleChatSubmit(event) {
    event.preventDefault();
    if (!chatText.trim()) return;
    setChatNote("Checking is not connected yet.");
    setChatText("");
  }

  return (
    <div
      onDragOver={(event) => {
        event.preventDefault();
        setDragging(true);
      }}
      onDragLeave={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget)) {
          setDragging(false);
        }
      }}
      onDrop={(event) => {
        event.preventDefault();
        setDragging(false);
        handleShotFiles(event.dataTransfer.files);
      }}
      className={[
        "flex min-h-0 flex-1 flex-col transition-colors",
        dragging ? "bg-raised/40" : "",
      ].join(" ")}
    >
      {/* Top header with title, rename, and way back to source */}
      <div className="flex shrink-0 flex-wrap items-center justify-between gap-4 border-b border-line/60 px-8 py-4">
        <SessionTitleEditor title={session.title} onRename={onRename} />

        <button
          type="button"
          onClick={onBackToSource}
          className="inline-flex shrink-0 items-center gap-2 rounded-lg border border-line px-3.5 py-2 font-mono text-[10px] uppercase tracking-[0.16em] text-muted transition hover:border-amber/50 hover:text-amber"
        >
          <BackIcon />
          Back to source
        </button>
      </div>

      {/* Three vertical bands */}
      <div className="flex min-h-0 flex-1 flex-col justify-between gap-6 px-8 py-6">
        {/* Top third: Files to check strip */}
        <section
          aria-labelledby="files-to-check-heading"
          className={[
            "flex min-h-[210px] shrink-0 basis-1/3 flex-col rounded-xl border bg-panel p-5 transition",
            dragging ? "border-amber" : "border-line",
          ].join(" ")}
        >
          <h1
            id="files-to-check-heading"
            className="text-[14px] font-medium tracking-[0.02em] text-ivory"
          >
            Files to check
          </h1>

          {uploadError ? (
            <p
              role="alert"
              className="mt-3 rounded-lg border border-ember/40 bg-ember/10 px-3 py-2 text-[12.5px] text-ember"
            >
              {uploadError}
            </p>
          ) : null}

          {session.shots.length > 0 ? (
            <ul className="mt-3 flex flex-1 items-center gap-3 overflow-x-auto overflow-y-hidden pb-1">
              {session.shots.map((shot) => (
                <li
                  key={shot.id}
                  className="relative w-32 shrink-0 overflow-hidden rounded-lg border border-line bg-ink"
                >
                  <div className="aspect-[4/3] w-full overflow-hidden bg-raised">
                    {shot.url ? (
                      <img
                        src={shot.url}
                        alt={shot.name}
                        className="h-full w-full object-cover"
                      />
                    ) : null}
                  </div>
                  <p
                    title={shot.name}
                    className="truncate px-2 py-1.5 text-[11px] text-muted"
                  >
                    {shot.name}
                  </p>
                  <button
                    type="button"
                    onClick={() => onRemoveFile(shot.id)}
                    aria-label={`Remove ${shot.name}`}
                    className="absolute right-1.5 top-1.5 inline-flex h-6 w-6 items-center justify-center rounded-md border border-line bg-ink/90 text-ivory transition hover:border-ember hover:text-ember"
                  >
                    <CloseIcon />
                  </button>
                </li>
              ))}
            </ul>
          ) : (
            <div className="mt-4 flex flex-1 items-center justify-center rounded-lg border border-dashed border-line px-4 text-center">
              <p className="text-[13px] text-muted">
                No files added yet. Drop images here or use the upload button below.
              </p>
            </div>
          )}
        </section>

        {/* Middle: Compared with the source + upload button */}
        <section
          aria-labelledby="compared-source-heading"
          className="flex flex-1 flex-col items-center justify-center gap-5 px-4 text-center"
        >
          <div className="flex flex-col items-center gap-2">
            <h2
              id="compared-source-heading"
              className="font-display text-[32px] leading-tight text-ivory"
            >
              Compared with the source
            </h2>

            <div className="flex flex-wrap items-center justify-center gap-2">
              {session.masterShots.map((file) => (
                <span
                  key={file.id}
                  className="inline-flex items-center gap-2 rounded-full border border-line bg-panel px-2.5 py-1 text-[11.5px] text-muted"
                >
                  {file.url ? (
                    <img
                      src={file.url}
                      alt=""
                      className="h-4 w-4 rounded-sm object-cover"
                    />
                  ) : null}
                  <span className="max-w-[160px] truncate">{file.name}</span>
                </span>
              ))}
              {session.shotSheet ? (
                <span className="inline-flex items-center rounded-full border border-line bg-panel px-2.5 py-1 text-[11.5px] text-muted">
                  <span className="max-w-[200px] truncate">{session.shotSheet.name}</span>
                </span>
              ) : null}
            </div>
          </div>

          <div>
            <label htmlFor={uploadInputId} className="sr-only">
              Upload files to check
            </label>
            <input
              ref={uploadInputRef}
              id={uploadInputId}
              type="file"
              multiple
              accept={IMAGE_ACCEPT}
              onChange={(event) => {
                handleShotFiles(event.target.files);
                event.target.value = "";
              }}
              className="sr-only"
            />
            <button
              type="button"
              onClick={() => uploadInputRef.current?.click()}
              className="rounded-lg bg-amber px-6 py-3 text-[13.5px] font-semibold text-ink transition hover:bg-amber-soft"
            >
              Upload the files, no limit
            </button>
          </div>
        </section>

        {/* Bottom: Chat input */}
        <section aria-label="Message" className="shrink-0">
          <form onSubmit={handleChatSubmit} className="mx-auto flex max-w-3xl items-center gap-3">
            <label htmlFor={chatInputId} className="sr-only">
              Message
            </label>
            <input
              id={chatInputId}
              type="text"
              value={chatText}
              onChange={(event) => {
                setChatText(event.target.value);
                if (chatNote) setChatNote("");
              }}
              placeholder="Type here"
              className="min-w-0 flex-1 rounded-xl border border-line bg-panel px-4 py-3 text-[14px] text-ivory placeholder:text-muted/70 focus:border-amber/60 focus:outline-none"
            />
            <button
              type="submit"
              className="shrink-0 rounded-xl border border-line bg-raised px-5 py-3 font-mono text-[10px] uppercase tracking-[0.16em] text-ivory transition hover:border-amber/60 hover:text-amber"
            >
              Send
            </button>
          </form>
          {chatNote ? (
            <p className="mx-auto mt-2 max-w-3xl text-center text-[12px] text-muted">
              {chatNote}
            </p>
          ) : null}
        </section>
      </div>
    </div>
  );
}
