import QAReport from "./QAReport";
import CorrectedPrompt from "./CorrectedPrompt";
import { imageUrl } from "../services/sessionApi";

function formatTime(iso) {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

export default function ChatMessageBubble({ message, sessionId, assetsById }) {
  const isUser = message.role === "user";
  const attachments = (message.asset_ids ?? [])
    .map((id) => assetsById.get(id))
    .filter(Boolean);
  const rich = Boolean(message.report || message.corrected_prompt);

  return (
    <article className={["animate-[fadeup_300ms_ease-out]", isUser ? "flex justify-end" : ""].join(" ")}>
      <div className={isUser ? "max-w-[88%] sm:max-w-[75%]" : "w-full"}>
        <div
          className={[
            "flex items-center gap-2 font-mono text-[9px] uppercase tracking-[0.16em]",
            isUser ? "justify-end text-muted/70" : "text-muted/70",
          ].join(" ")}
        >
          <span>{isUser ? "You" : "IMG QA"}</span>
          <span className="text-muted/35">{formatTime(message.created_at)}</span>
        </div>

        <div
          className={[
            "mt-1.5",
            isUser
              ? "rounded-xl border border-amber/25 bg-amber/[0.07] px-4 py-3"
              : "rounded-xl border border-line bg-panel px-4 py-3.5",
          ].join(" ")}
        >
          <p className="whitespace-pre-wrap text-[13px] leading-relaxed text-ivory/90">
            {message.text}
          </p>

          {attachments.length ? (
            <div className="mt-3 flex flex-wrap gap-2">
              {attachments.map((asset) => (
                <img
                  key={asset.id}
                  src={imageUrl(sessionId, asset.id)}
                  alt={`Attached ${asset.role} ${asset.filename}`}
                  loading="lazy"
                  className="h-16 w-16 rounded-md border border-line object-cover"
                />
              ))}
            </div>
          ) : null}
        </div>

        {rich ? (
          <div className="mt-3 space-y-3">
            {message.report ? <QAReport report={message.report} /> : null}
            {message.corrected_prompt ? (
              <CorrectedPrompt prompt={message.corrected_prompt} />
            ) : null}
          </div>
        ) : null}
      </div>
    </article>
  );
}
