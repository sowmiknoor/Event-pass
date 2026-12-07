// Feature 3 - AI-Powered Attendee Networking Matcher (opt-in).
// Matches use the attendee's Feature 1 interests, skills and goals (cosine
// similarity) plus sessions both people saved or registered for (Feature 2).
import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { networkingApi } from "../../api/endpoints.js";
import { useAuth } from "../../auth/AuthContext.jsx";
import { Icon, icons } from "../../components/icons.jsx";
import InterestChip from "../../components/InterestChip.jsx";
import SkillsInput from "../../components/SkillsInput.jsx";
import { Button, Card, ErrorBox, Field, Pill, Spinner, inputCls, useToast } from "../../components/ui.jsx";
import { useLiveRefresh } from "../../hooks/useLive.js";

const initials = (name) => name.split(" ").filter(Boolean).slice(0, 2).map((p) => p[0].toUpperCase()).join("");

function Avatar({ name }) {
  return (
    <span className="flex size-12 shrink-0 items-center justify-center rounded-full bg-brand-tint text-sm font-semibold text-brand">
      {initials(name)}
    </span>
  );
}

function Chips({ items, tone = "neutral", check }) {
  const styles = { neutral: "bg-chip text-muted", success: "bg-success-soft text-success" };
  return (
    <div className="flex flex-wrap gap-1.5">
      {items.map((t) => (
        <span key={t} className={`flex items-center gap-1 rounded-full px-2.5 py-1 text-xs font-medium ${styles[tone]}`}>
          {check && <Icon src={icons.checkGreenSm} size={12} />}{t}
        </span>
      ))}
    </div>
  );
}

// ---------- profile form ----------
function ProfileForm({ profile, onSaved, onCancel }) {
  const toast = useToast();
  const { user } = useAuth();
  const [form, setForm] = useState({
    opted_in: profile.opted_in,   // explicit opt-in: never pre-ticked
    headline: profile.headline || "", bio: profile.bio || "",
    skills: profile.skills, goals: profile.goals, linkedin_url: profile.linkedin_url || "",
  });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value });
  const toggleGoal = (g) => setForm((f) => ({ ...f, goals: f.goals.includes(g) ? f.goals.filter((x) => x !== g) : [...f.goals, g] }));

  const submit = async (e) => {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      const saved = await networkingApi.saveProfile(user.id, {
        ...form, headline: form.headline || null, bio: form.bio || null, linkedin_url: form.linkedin_url || null,
      });
      toast(saved.opted_in ? "Networking profile saved - you are visible to matches" : "Networking turned off");
      onSaved(saved);
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  };

  return (
    <Card className="p-6">
      <form onSubmit={submit} className="flex flex-col gap-5">
        <div className="flex flex-col gap-1">
          <h2 className="text-lg font-bold text-ink">Your networking profile</h2>
          <p className="text-sm text-muted">
            Only attendees who opt in can see each other. Your email and LinkedIn are shared only after you accept a connection.
          </p>
        </div>

        <label className="flex items-center gap-3 rounded-[10px] border border-line bg-canvas px-4 py-3 text-sm font-medium text-ink">
          <input type="checkbox" checked={form.opted_in} onChange={set("opted_in")} className="size-4" />
          Show me in networking matches
        </label>

        <div className="grid gap-4 md:grid-cols-2">
          <Field label="Headline" hint="One line about you">
            <input className={inputCls} maxLength={150} value={form.headline} onChange={set("headline")}
              placeholder="e.g. CSE student building ML for healthcare" />
          </Field>
          <Field label="LinkedIn (optional)" hint="Shared only with accepted connections">
            <input className={inputCls} type="url" value={form.linkedin_url} onChange={set("linkedin_url")}
              placeholder="https://linkedin.com/in/you" />
          </Field>
        </div>
        <Field label="About you (optional)"
          hint="Your headline and this text are analysed (TF-IDF) to find people who write about the same topics">
          <textarea className={inputCls} rows={3} maxLength={1000} value={form.bio} onChange={set("bio")} />
        </Field>

        <div className="flex flex-col gap-2">
          <p className="text-[13px] font-medium text-ink">
            Your interests <span className="font-normal text-muted">- from Discover, used for matching</span>
          </p>
          {profile.interests.length
            ? <Chips items={profile.interests} />
            : <p className="text-sm text-muted">No interests yet.</p>}
          <Link to="/discover" className="text-[13px] font-semibold text-brand">Edit interests on Discover</Link>
        </div>

        <Field label="Skills" hint="The same skills you set on Discover - changing them here updates your recommendations too">
          <SkillsInput value={form.skills} onChange={(skills) => setForm({ ...form, skills })} />
        </Field>

        <div className="flex flex-col gap-2">
          <p className="text-[13px] font-medium text-ink">Networking goals</p>
          <div className="flex flex-wrap gap-2">
            {profile.goal_options.map((g) => (
              <InterestChip key={g} label={g} selected={form.goals.includes(g)} onClick={() => toggleGoal(g)} />
            ))}
          </div>
        </div>

        <ErrorBox>{error}</ErrorBox>
        <div className="flex gap-3">
          <Button type="submit" disabled={busy}>
            {busy ? "Saving…" : form.opted_in ? (profile.opted_in ? "Save profile" : "Save and join networking") : "Save without joining"}
          </Button>
          {onCancel && <Button variant="ghost" onClick={onCancel}>Cancel</Button>}
        </div>
      </form>
    </Card>
  );
}

// ---------- match card ----------
function MatchCard({ m, onConnect, onAccept, onWithdraw }) {
  const { user } = useAuth();
  const [composing, setComposing] = useState(false);
  const [message, setMessage] = useState("");
  const [ice, setIce] = useState(null);           // { why, opener, source, ai_available } | "loading" | { error }
  const c = m.connection;

  const suggest = async () => {
    setIce("loading");
    try {
      setIce(await networkingApi.icebreaker(user.id, m.user_id));
    } catch (e) {
      setIce({ error: e.message });
    }
  };
  const useOpener = () => {
    setMessage(ice.opener.slice(0, 300));
    setComposing(true);
  };
  return (
    <Card className="flex flex-col gap-3 p-5">
      <div className="flex items-start gap-3">
        <Avatar name={m.name} />
        <div className="min-w-0 flex-1">
          <p className="font-semibold text-ink">{m.name}</p>
          {m.headline && <p className="text-[13px] text-muted">{m.headline}</p>}
        </div>
        <span className="rounded-full bg-brand px-2.5 py-1 text-xs font-bold text-white">{m.match_score}% match</span>
      </div>

      <div className="flex flex-col gap-2 rounded-[10px] bg-brand-soft p-3 text-[13px] text-brand-ink">
        <p className="font-semibold">Why you match</p>
        {m.shared_interests.length > 0 && <Chips items={m.shared_interests} tone="success" check />}
        {m.shared_skills.length > 0 && <p>Shared skills: {m.shared_skills.join(", ")}</p>}
        {m.shared_goals.length > 0 && <p>Both want to: {m.shared_goals.join(", ").toLowerCase()}</p>}
        {m.complementary_goals.map((t) => <p key={t}>{t}</p>)}
        {m.shared_sessions.length > 0 && (
          <p>You'll both attend: {m.shared_sessions.map((s) => s.title).join(", ")}</p>
        )}
        {m.shared_terms?.length > 0 && (
          <p>You both mention: {m.shared_terms.map((t) => `“${t}”`).join(", ")}</p>
        )}
      </div>

      {!ice && (
        <Button size="sm" variant="secondary" className="self-start" onClick={suggest}>Suggest an icebreaker</Button>
      )}
      {ice === "loading" && <p className="text-[13px] text-muted">Writing an icebreaker…</p>}
      {ice?.error && <ErrorBox>{ice.error}</ErrorBox>}
      {ice?.opener && (
        <div className="flex flex-col gap-2 rounded-[10px] border border-line bg-canvas p-3 text-[13px]">
          <p className="text-ink">{ice.why}</p>
          <p className="rounded-lg bg-white px-3 py-2 italic text-ink">“{ice.opener}”</p>
          <p className="text-xs text-muted">
            {ice.source === "gemini" ? "Written by Gemini AI from your shared profile facts."
              : ice.ai_available ? "Gemini was unavailable, so this was built from your shared profile facts."
                : "Built from your shared profile facts. (Add a Gemini API key on the server for AI-written suggestions.)"}
          </p>
          {!c && (
            <div className="flex gap-2">
              <Button size="xs" onClick={useOpener}>Use this message</Button>
              <Button size="xs" variant="ghost" onClick={suggest}>Try again</Button>
            </div>
          )}
        </div>
      )}

      {m.skills.length > 0 && <Chips items={m.skills} />}
      {m.bio && <p className="text-[13px] text-muted">{m.bio}</p>}

      <div className="mt-auto border-t border-line pt-3">
        {!c && !composing && <Button size="sm" onClick={() => setComposing(true)}>Connect</Button>}
        {!c && composing && (
          <div className="flex flex-col gap-2">
            <textarea className={inputCls} rows={2} maxLength={300} autoFocus value={message}
              onChange={(e) => setMessage(e.target.value)} placeholder="Add a short note (optional)" />
            <div className="flex gap-2">
              <Button size="sm" onClick={() => onConnect(m, message.trim() || null)}>Send request</Button>
              <Button size="sm" variant="ghost" onClick={() => setComposing(false)}>Cancel</Button>
            </div>
          </div>
        )}
        {c?.status === "pending" && c.direction === "outgoing" && (
          <div className="flex items-center gap-3">
            <Pill tone="warning">Request sent</Pill>
            <Button size="xs" variant="ghost" onClick={() => onWithdraw(c.connection_id)}>Withdraw</Button>
          </div>
        )}
        {c?.status === "pending" && c.direction === "incoming" && (
          <Button size="sm" onClick={() => onAccept(c.connection_id)}>Accept their request</Button>
        )}
        {c?.status === "accepted" && <Pill tone="success">Connected ✓</Pill>}
        {c?.status === "declined" && <Button size="sm" variant="secondary" onClick={() => setComposing(true)}>Connect again</Button>}
      </div>
    </Card>
  );
}

// ---------- page ----------
export default function Networking() {
  const { user } = useAuth();
  const toast = useToast();
  const [profile, setProfile] = useState(null);
  const [matches, setMatches] = useState(null);
  const [conns, setConns] = useState({ incoming: [], outgoing: [], connected: [] });
  const [tab, setTab] = useState("matches");
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      const p = await networkingApi.profile(user.id);
      setProfile(p);
      const c = await networkingApi.connections(user.id);
      setConns(c);
      setMatches(p.opted_in ? await networkingApi.matches(user.id) : null);
    } catch (e) {
      setError(e.message);
    }
  }, [user.id]);

  useEffect(() => { load(); }, [load]);
  useLiveRefresh(load);                    // real time: fresh seats, counts and states every minute

  const run = (fn, msg) => async (...args) => {
    try { await fn(...args); if (msg) toast(msg); load(); } catch (e) { toast(e.message, "error"); }
  };
  const connect = run((m, message) => networkingApi.connect(user.id, m.user_id, message), "Connection request sent");
  const accept = run((id) => networkingApi.accept(user.id, id), "Connected - contact details are now shared");
  const decline = run((id) => networkingApi.decline(user.id, id), "Request declined");
  const withdraw = run((id) => networkingApi.remove(user.id, id), "Request withdrawn");
  const removeConn = run((id) => networkingApi.remove(user.id, id), "Connection removed");

  if (error) return <ErrorBox>{error}</ErrorBox>;
  if (!profile) return <Spinner />;

  const header = (
    <div className="flex flex-col gap-1.5">
      <p className="text-xs font-semibold text-brand">Attendee Networking</p>
      <h1 className="text-[30px] font-bold leading-[38px] text-ink">Networking</h1>
      <p className="max-w-2xl text-[15px] text-muted">
        Meet attendees who share your interests, skills and goals. Opt-in only.
      </p>
    </div>
  );

  if (!profile.opted_in || tab === "profile") {
    return (
      <div className="flex flex-col gap-7">
        {header}
        <ProfileForm profile={profile} onCancel={profile.opted_in ? () => setTab("matches") : null}
          onSaved={(p) => { setProfile(p); setTab("matches"); load(); }} />
      </div>
    );
  }

  const TABS = [["matches", "Matches", matches?.total], ["requests", "Requests", conns.incoming.length],
    ["connections", "Connections", conns.connected.length], ["profile", "My profile"]];

  return (
    <div className="flex flex-col gap-7">
      {header}
      <div className="flex flex-wrap gap-1 self-start rounded-xl border border-line bg-white p-1">
        {TABS.map(([key, label, count]) => (
          <button key={key} type="button" onClick={() => setTab(key)}
            className={`flex items-center gap-1.5 rounded-[9px] px-3.5 py-[7px] text-[13px] font-semibold ${
              tab === key ? "bg-brand text-white" : "text-muted hover:text-ink"}`}>
            {label}{count > 0 && <span className={`text-xs font-medium ${tab === key ? "text-brand-tint" : ""}`}>{count}</span>}
          </button>
        ))}
      </div>

      {tab === "matches" && (!matches ? <Spinner /> : matches.matches.length === 0 ? (
        <Card className="p-10 text-center text-sm text-muted">
          No matches yet. {matches.opted_in_attendees === 0
            ? "You are the first attendee to turn on networking - matches appear as others opt in."
            : "Nobody shares your interests, skills or goals yet. Add more skills or interests to widen your matches."}
        </Card>
      ) : (
        <div className="grid gap-5 md:grid-cols-2 xl:grid-cols-3">
          {matches.matches.map((m) => (
            <MatchCard key={m.user_id} m={m} onConnect={connect} onAccept={accept} onWithdraw={withdraw} />
          ))}
        </div>
      ))}

      {tab === "requests" && (
        <div className="grid gap-6 lg:grid-cols-2">
          <Card>
            <h2 className="border-b border-line px-6 py-4 font-bold">Received ({conns.incoming.length})</h2>
            {conns.incoming.length === 0 && <p className="px-6 py-4 text-sm text-muted">No pending requests.</p>}
            {conns.incoming.map((r) => (
              <div key={r.connection_id} className="flex flex-col gap-2 border-b border-line px-6 py-4 last:border-0">
                <div className="flex items-center gap-3">
                  <Avatar name={r.name} />
                  <div className="flex-1">
                    <p className="font-semibold">{r.name}</p>
                    {r.headline && <p className="text-[13px] text-muted">{r.headline}</p>}
                  </div>
                  {r.match_score != null && <Pill>{r.match_score}% match</Pill>}
                </div>
                {r.message && <p className="rounded-[10px] bg-canvas px-3 py-2 text-[13px] text-ink">“{r.message}”</p>}
                <div className="flex gap-2">
                  <Button size="sm" onClick={() => accept(r.connection_id)}>Accept</Button>
                  <Button size="sm" variant="secondary" onClick={() => decline(r.connection_id)}>Decline</Button>
                </div>
              </div>
            ))}
          </Card>
          <Card>
            <h2 className="border-b border-line px-6 py-4 font-bold">Sent ({conns.outgoing.length})</h2>
            {conns.outgoing.length === 0 && <p className="px-6 py-4 text-sm text-muted">No requests waiting for a reply.</p>}
            {conns.outgoing.map((r) => (
              <div key={r.connection_id} className="flex items-center gap-3 border-b border-line px-6 py-4 last:border-0">
                <Avatar name={r.name} />
                <div className="flex-1"><p className="font-semibold">{r.name}</p><p className="text-[13px] text-muted">Waiting for a reply</p></div>
                <Button size="xs" variant="ghost" onClick={() => withdraw(r.connection_id)}>Withdraw</Button>
              </div>
            ))}
          </Card>
        </div>
      )}

      {tab === "connections" && (
        <Card>
          {conns.connected.length === 0 && <p className="p-6 text-sm text-muted">No connections yet. Send a request from Matches.</p>}
          {conns.connected.map((c) => (
            <div key={c.connection_id} className="flex flex-col gap-3 border-b border-line px-6 py-4 last:border-0 sm:flex-row sm:items-center">
              <Avatar name={c.name} />
              <div className="flex-1">
                <p className="font-semibold">{c.name}</p>
                {c.headline && <p className="text-[13px] text-muted">{c.headline}</p>}
                <p className="mt-1 flex flex-wrap gap-x-4 text-[13px]">
                  <a className="font-semibold text-brand" href={`mailto:${c.email}`}>{c.email}</a>
                  {c.linkedin_url && <a className="font-semibold text-brand" href={c.linkedin_url} target="_blank" rel="noreferrer">LinkedIn</a>}
                </p>
              </div>
              <Button size="xs" variant="ghost" onClick={() => removeConn(c.connection_id)}>Remove</Button>
            </div>
          ))}
        </Card>
      )}
    </div>
  );
}
