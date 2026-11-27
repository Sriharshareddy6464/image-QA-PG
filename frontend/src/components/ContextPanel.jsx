import PromptInput from "./PromptInput";
import { AddTile, AssetTile } from "./AssetTile";

const REFERENCE_ROLES = [
  { role: "character", label: "Character sheet", hint: "Identity & wardrobe" },
  { role: "environment", label: "Environment sheet", hint: "Set & lighting" },
  { role: "mastershot", label: "Mastershot", hint: "Framing & camera" },
];

const ROLE_LABELS = {
  character: "Character",
  environment: "Environment",
  mastershot: "Mastershot",
  generated: "Version",
};

const ROLE_PREFIX = { character: "C", environment: "E", mastershot: "M", generated: "G" };

function labelsFor(assets) {
  const counters = {};
  const labels = {};
  for (const asset of assets) {
    const prefix = ROLE_PREFIX[asset.role];
    counters[prefix] = (counters[prefix] ?? 0) + 1;
    labels[asset.id] = `${prefix}${counters[prefix]}`;
  }
  return labels;
}

function Section({ title, note, children }) {
  return (
    <section className="border-t border-line/70 pt-5 first:border-t-0 first:pt-0">
      <div className="mb-3 flex items-baseline justify-between gap-2">
        <h2 className="eyebrow">{title}</h2>
        {note ? (
          <span className="font-mono text-[9px] uppercase tracking-[0.14em] text-muted/60">
            {note}
          </span>
        ) : null}
      </div>
      {children}
    </section>
  );
}

export default function ContextPanel({
  sessionId,
  assets,
  promptDraft,
  promptDirty,
  savingPrompt,
  uploadingRole,
  disabled,
  onPromptChange,
  onSavePrompt,
  onUpload,
  onRemove,
}) {
  const labels = labelsFor(assets);
  const byRole = (role) => assets.filter((asset) => asset.role === role);
  const generated = byRole("generated");
  const busy = disabled || Boolean(uploadingRole);

  return (
    <div className="space-y-5 rounded-xl border border-line bg-panel/70 p-4">
      <Section title="Original prompt" note="Required">
        <PromptInput value={promptDraft} onChange={onPromptChange} />
        <div className="mt-2.5 flex items-center justify-between gap-2">
          <p className="text-[10.5px] leading-relaxed text-muted/70">
            {promptDirty ? "Unsaved changes" : "Saved to this session"}
          </p>
          <button
            type="button"
            disabled={!promptDirty || savingPrompt || !promptDraft.trim()}
            onClick={onSavePrompt}
            className="rounded-lg border border-amber/50 px-3 py-1.5 font-mono text-[9px] uppercase tracking-[0.16em] text-amber transition hover:bg-amber/10 disabled:cursor-not-allowed disabled:border-line disabled:text-muted/50"
          >
            {savingPrompt ? "Saving…" : "Save prompt"}
          </button>
        </div>
      </Section>

      {REFERENCE_ROLES.map(({ role, label, hint }) => {
        const roleAssets = byRole(role);
        return (
          <Section key={role} title={label} note={hint}>
            <div className="space-y-2">
              {roleAssets.map((asset) => (
                <AssetTile
                  key={asset.id}
                  sessionId={sessionId}
                  asset={asset}
                  label={`${labels[asset.id]} · ${ROLE_LABELS[role]}`}
                  disabled={busy}
                  onRemove={() => onRemove(asset)}
                  onReplace={(file) => onUpload(role, file, asset.id)}
                />
              ))}
              <AddTile
                id={`upload-${role}`}
                label={label.toLowerCase()}
                disabled={busy}
                onFile={(file) => onUpload(role, file, null)}
              />
            </div>
          </Section>
        );
      })}

      <Section title="Generated versions" note="Newest sent to QA">
        <div className="space-y-2">
          {generated.length ? (
            <div className="grid grid-cols-2 gap-2">
              {generated.map((asset) => (
                <AssetTile
                  key={asset.id}
                  sessionId={sessionId}
                  asset={asset}
                  label={labels[asset.id]}
                  disabled={busy}
                  onRemove={() => onRemove(asset)}
                  onReplace={(file) => onUpload("generated", file, asset.id)}
                />
              ))}
            </div>
          ) : (
            <p className="rounded-lg border border-line/70 bg-ink/40 px-3 py-2.5 text-[10.5px] leading-relaxed text-muted/75">
              Upload the frame you want reviewed. Add more versions as they are generated.
            </p>
          )}
          <AddTile
            id="upload-generated"
            label="generated version"
            disabled={busy}
            onFile={(file) => onUpload("generated", file, null)}
          />
        </div>
      </Section>
    </div>
  );
}
