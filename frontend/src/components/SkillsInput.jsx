// Type a skill and press Enter (or comma-separate several). Used by the Feature 1
// interest picker and the Feature 3 networking profile - both edit the same skills.
import { useState } from "react";
import { Button, inputCls } from "./ui.jsx";

export const MAX_SKILLS = 15;

export default function SkillsInput({ value, onChange, placeholder = "e.g. Python, UI design, Public speaking" }) {
  const [draft, setDraft] = useState("");
  const add = () => {
    const parts = draft.split(",").map((s) => s.trim().replace(/\s+/g, " ")).filter(Boolean);
    const lower = value.map((v) => v.toLowerCase());
    const fresh = parts.filter((p, i) => !lower.includes(p.toLowerCase())
      && parts.findIndex((q) => q.toLowerCase() === p.toLowerCase()) === i);
    onChange([...value, ...fresh].slice(0, MAX_SKILLS));
    setDraft("");
  };
  return (
    <div className="flex flex-col gap-2">
      <div className="flex gap-2">
        <input className={inputCls} value={draft} placeholder={placeholder} maxLength={40}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); add(); } }} />
        <Button variant="secondary" size="sm" onClick={add} disabled={!draft.trim() || value.length >= MAX_SKILLS}>Add</Button>
      </div>
      {value.length > 0 && (
        <div className="flex flex-wrap gap-2">
          {value.map((s) => (
            <button key={s} type="button" onClick={() => onChange(value.filter((x) => x !== s))} title="Remove"
              className="rounded-full border border-brand bg-brand-soft px-3 py-1 text-[13px] font-semibold text-brand hover:bg-brand-tint">
              {s} ×
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
