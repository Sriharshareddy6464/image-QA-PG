import { IS_SAMPLE_DATA } from "../../services/queryStore";

export default function SampleDataBadge() {
  if (!IS_SAMPLE_DATA) return null;
  return (
    <span className="inline-flex items-center whitespace-nowrap rounded-full border border-line px-2.5 py-1 font-mono text-[9px] uppercase tracking-[0.16em] text-muted">
      Sample data
    </span>
  );
}
