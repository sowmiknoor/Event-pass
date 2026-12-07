// Figma frame "Modal" (4:593): select at least 3 interests, grouped, searchable.
import { useEffect, useMemo, useState } from "react";
import { interestsApi } from "../../api/endpoints.js";
import { Icon, icons } from "../icons.jsx";
import InterestChip from "../InterestChip.jsx";
import SkillsInput from "../SkillsInput.jsx";
import { Button, CloseButton, ErrorBox, Modal } from "../ui.jsx";

export const MIN_INTERESTS = 3;

export default function InterestPickerModal({ attendeeId, initialIds, initialSkills = [], onClose, onSaved }) {
  const [groups, setGroups] = useState([]);
  const [selected, setSelected] = useState(() => new Set(initialIds));
  const [skills, setSkills] = useState(initialSkills);
  const [search, setSearch] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    interestsApi.all().then((r) => setGroups(r.groups)).catch((e) => setError(e.message));
  }, []);

  const visible = useMemo(() => {
    const q = search.trim().toLowerCase();
    return groups
      .map((g) => ({ ...g, interests: g.interests.filter((i) => i.name.toLowerCase().includes(q)) }))
      .filter((g) => g.interests.length);
  }, [groups, search]);

  const toggle = (id) =>
    setSelected((s) => {
      const next = new Set(s);
      next.has(id) ? next.delete(id) : next.add(id);
      return next;
    });

  const enough = selected.size >= MIN_INTERESTS;

  const save = async () => {
    setSaving(true);
    setError("");
    try {
      let result = await interestsApi.save(attendeeId, [...selected]);
      if (JSON.stringify(skills) !== JSON.stringify(initialSkills)) result = await interestsApi.saveSkills(attendeeId, skills);
      onSaved(result);
    } catch (e) {
      setError(e.message);
      setSaving(false);
    }
  };

  return (
    <Modal onClose={onClose}>
      <div className="flex flex-col gap-6 px-9 py-8">
        <div className="flex items-start justify-between">
          <div className="flex flex-col gap-2">
            <p className="text-xs font-semibold text-brand">Interests</p>
            <h2 className="text-[26px] font-bold leading-[34px] text-ink">Select Your Interests</h2>
            <p className="text-sm text-muted">Choose at least {MIN_INTERESTS} topics.</p>
          </div>
          <CloseButton onClick={onClose} />
        </div>

        <label className="flex h-11 items-center gap-2 rounded-xl border border-line bg-canvas px-3.5">
          <Icon src={icons.search} size={16} />
          <input autoFocus value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search topics..."
            className="w-full bg-transparent text-sm text-ink placeholder:text-muted focus:outline-none" />
        </label>

        {visible.map((g) => (
          <section key={g.group} className="flex flex-col gap-2.5">
            <h3 className="text-[13px] font-semibold text-muted">{g.group}</h3>
            <div className="flex flex-wrap gap-2">
              {g.interests.map((i) => (
                <InterestChip key={i.id} label={i.name} selected={selected.has(i.id)} onClick={() => toggle(i.id)} />
              ))}
            </div>
          </section>
        ))}
        {groups.length > 0 && visible.length === 0 && (
          <p className="text-sm text-muted">No topics match “{search}”.</p>
        )}

        <section className="flex flex-col gap-2.5 border-t border-line pt-5">
          <h3 className="text-[13px] font-semibold text-muted">
            Your skills <span className="font-normal">(optional) - sessions that use them rank higher</span>
          </h3>
          <SkillsInput value={skills} onChange={setSkills} />
        </section>

        <div className={`flex items-center gap-2 rounded-xl px-3.5 py-3 text-[13px] font-medium ${
          enough ? "bg-success-soft text-success" : "bg-warning-soft text-warning"}`}>
          {enough && <Icon src={icons.checkGreen} size={16} />}
          {enough
            ? `${selected.size} selected`
            : `${selected.size} selected - choose ${MIN_INTERESTS - selected.size} more`}
        </div>
        <ErrorBox>{error}</ErrorBox>

        <div className="flex items-center justify-between">
          <Button variant="ghost" onClick={onClose}>Skip</Button>
          <Button onClick={save} disabled={!enough || saving}>{saving ? "Saving…" : "Save"}</Button>
        </div>
      </div>
    </Modal>
  );
}
