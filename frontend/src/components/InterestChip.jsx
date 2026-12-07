// Figma component "event card" (1:51): interest chip, Selected / Default.
// Reused by the interest picker, the Discover interest strip, and later by the
// Feature 3 networking profile and organizer session tagging.
import { Icon, icons } from "./icons.jsx";

export default function InterestChip({ label, selected = false, onClick, title, className = "" }) {
  return (
    <button
      type="button"
      onClick={onClick}
      title={title}
      aria-pressed={selected}
      className={`flex shrink-0 items-center gap-1.5 rounded-full border px-3.5 py-[7px] text-[13px] transition-colors ${
        selected
          ? "border-brand bg-brand-soft font-semibold text-brand hover:bg-brand-tint"
          : "border-line bg-white font-medium text-ink hover:border-brand/40"
      } ${className}`}
    >
      {selected && <Icon src={icons.checkIndigo} size={14} />}
      {label}
    </button>
  );
}
