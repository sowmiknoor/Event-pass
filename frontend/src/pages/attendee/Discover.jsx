// Feature 1 - Discover screen. Two states from Figma:
//   "Discover" (2:2)                    attendee has interests -> ranked recommendations
//   "Discover with no interest" (4:269) no interests -> personalise banner + popular/featured
import { useCallback, useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { interestsApi } from "../../api/endpoints.js";
import { useAuth } from "../../auth/AuthContext.jsx";
import BrowseEvents from "../../components/BrowseEvents.jsx";
import EventCard from "../../components/EventCard.jsx";
import BestMatchCard from "../../components/feature1/BestMatchCard.jsx";
import InterestPickerModal from "../../components/feature1/InterestPickerModal.jsx";
import SessionDetailsModal from "../../components/feature1/SessionDetailsModal.jsx";
import { Icon, icons } from "../../components/icons.jsx";
import InterestChip from "../../components/InterestChip.jsx";
import { Button, Dropdown, ErrorBox, SectionTitle, Spinner, useToast } from "../../components/ui.jsx";
import useSessionActions from "../../hooks/useSessionActions.js";
import { useLiveRefresh } from "../../hooks/useLive.js";

const TYPE_ORDER = ["Talk", "Workshop", "Competition", "Showcase", "Keynote", "Ceremony"];
const plural = (t) => (t.endsWith("y") ? `${t.slice(0, -1)}ies` : `${t}s`);
const SORTS = [
  { value: "best_match", label: "Best match" },
  { value: "time", label: "Time" },
  { value: "popular", label: "Popularity" },
];
const PAGE = 6;

function Heading({ eventTitle, name, subtitle }) {
  return (
    <div className="flex flex-col gap-1.5">
      {eventTitle && <p className="text-xs font-semibold text-brand">{eventTitle}</p>}
      <h1 className="text-[30px] font-bold leading-[38px] text-ink">Hi, {name.split(" ")[0]}</h1>
      <p className="text-[15px] text-muted">{subtitle}</p>
    </div>
  );
}

function TypeTabs({ counts, total, value, onChange }) {
  const types = Object.keys(counts).sort((a, b) => {
    const ia = TYPE_ORDER.indexOf(a), ib = TYPE_ORDER.indexOf(b);
    return (ia < 0 ? 99 : ia) - (ib < 0 ? 99 : ib);
  });
  const tab = (key, label, count) => {
    const active = value === key;
    return (
      <button key={key || "all"} type="button" onClick={() => onChange(key)}
        className={`flex items-center gap-1.5 rounded-[9px] px-3.5 py-[7px] ${active ? "bg-brand text-white" : "text-muted hover:text-ink"}`}>
        <span className="text-[13px] font-semibold">{label}</span>
        <span className={`text-xs font-medium ${active ? "text-brand-tint" : ""}`}>{count}</span>
      </button>
    );
  };
  return (
    <div className="flex flex-wrap gap-1 rounded-xl border border-line bg-white p-1">
      {tab("", "All", total)}
      {types.map((t) => tab(t, plural(t), counts[t]))}
    </div>
  );
}

export default function Discover() {
  const { user } = useAuth();
  const toast = useToast();
  const [params, setParams] = useSearchParams();
  const q = params.get("q") || "";
  const [type, setType] = useState("");
  const [day, setDay] = useState("");
  const [sort, setSort] = useState("best_match");
  const [limit, setLimit] = useState(PAGE);
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [pickerOpen, setPickerOpen] = useState(false);
  const [bannerHidden, setBannerHidden] = useState(false);
  const [details, setDetails] = useState(null);
  const actions = useSessionActions(user.id);

  const load = useCallback(() => {
    setError("");
    return interestsApi
      .recommendations(user.id, { type, day, sort, q, limit })
      .then(setData)
      .catch((e) => setError(e.message));
  }, [user.id, type, day, sort, q, limit]);

  useEffect(() => { load(); }, [load]);
  useLiveRefresh(load);                    // real time: fresh seats, counts and states every minute

  if (error) return <ErrorBox>{error}</ErrorBox>;
  if (!data) return <Spinner />;

  const interestIds = data.interests.map((i) => i.id);
  const eventTitle = data.event?.title;

  const removeInterest = async (interest) => {
    try {
      await interestsApi.remove(user.id, interest.id);
      toast(`Removed “${interest.name}”`);
      load();
    } catch (e) {
      toast(e.message, "error");
    }
  };

  const cardProps = (s) => ({
    session: actions.withLive(s),
    registered: actions.registered.has(s.session_id),
    onRegister: () => actions.register(s),
    onOpen: () => setDetails(s),
  });

  const modals = (
    <>
      {pickerOpen && (
        <InterestPickerModal attendeeId={user.id} initialIds={interestIds} initialSkills={data.skills}
          onClose={() => setPickerOpen(false)}
          onSaved={() => { setPickerOpen(false); toast("Interests saved"); load(); }} />
      )}
      {details && (
        <SessionDetailsModal attendeeId={user.id} session={actions.withLive(details)}
          registered={actions.registered.has(details.session_id)} scheduled={actions.scheduled.has(details.session_id)}
          onRegister={() => actions.register(details)} onUnregister={() => actions.unregister(details)}
          onSchedule={() => actions.schedule(details)}
          onClose={() => setDetails(null)} />
      )}
    </>
  );

  // ---------- state 2: no interests yet ----------
  if (!data.has_interests) {
    return (
      <div className="flex flex-col gap-7">
        <Heading eventTitle={eventTitle} name={user.name} subtitle="You have not added any interests yet." />
        {!bannerHidden && (
          <div className="flex flex-col items-start justify-between gap-4 rounded-xl border border-brand-tint bg-brand-soft px-8 py-7 sm:flex-row sm:items-center">
            <div className="flex flex-col gap-1.5">
              <h2 className="text-xl font-bold text-ink">Add your interests</h2>
              <p className="text-sm text-muted">Select at least {data.min_interests} interests to get event recommendations.</p>
            </div>
            <div className="flex gap-2">
              <Button variant="ghost" onClick={() => setBannerHidden(true)}>Later</Button>
              <Button onClick={() => setPickerOpen(true)}>Add Interests</Button>
            </div>
          </div>
        )}
        <SectionTitle icon={icons.flame} title="Popular Sessions" subtitle="Most registered sessions across all events" />
        {data.popular.length === 0 ? (
          <div className="rounded-xl border border-dashed border-line bg-white p-8 text-center text-sm text-muted">
            No one has registered for a session yet. Popular sessions will appear here as attendees register.
          </div>
        ) : (
          <div className="grid gap-6 md:grid-cols-2 xl:grid-cols-3">
            {data.popular.map((s) => (
              <EventCard key={s.session_id} {...cardProps(s)} badge={s.badge} highlight={s.highlight} highlightTone="popular" />
            ))}
          </div>
        )}
        <SectionTitle icon={icons.star} title="Featured Sessions" subtitle="Highlighted by event organizers" />
        <div className="grid gap-6 md:grid-cols-2 xl:grid-cols-3">
          {data.featured.map((s) => (
            <EventCard key={s.session_id} {...cardProps(s)} badge={s.badge} highlight={s.highlight} highlightTone="popular" />
          ))}
        </div>
        <BrowseEvents />
        {modals}
      </div>
    );
  }

  // ---------- state 1: ranked recommendations ----------
  const best = data.best_match && actions.withLive(data.best_match);
  const days = data.event?.days || 0;
  return (
    <div className="flex flex-col gap-7">
      <div className="flex flex-col items-start justify-between gap-4 sm:flex-row sm:items-end">
        <Heading eventTitle={eventTitle} name={user.name}
          subtitle={`${data.total_matches} session${data.total_matches === 1 ? "" : "s"} match your interests`} />
        <div className="flex gap-3">
          <Button variant="secondary" icon={icons.pencil} onClick={() => setPickerOpen(true)}>Edit Interests</Button>
          <Link to="/schedule" className="inline-flex items-center gap-2 rounded-[10px] border border-line bg-white px-[18px] py-[10px] text-sm font-semibold text-ink hover:bg-canvas">
            <Icon src={icons.calendar} size={16} />My Schedule
          </Link>
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-2.5 rounded-[10px] border border-line bg-white px-[18px] py-3.5">
        <span className="text-[13px] font-semibold text-muted">Your interests</span>
        {data.interests.map((i) => (
          <InterestChip key={i.id} label={i.name} selected title="Click to remove" onClick={() => removeInterest(i)} />
        ))}
        <button type="button" onClick={() => setPickerOpen(true)}
          className="flex items-center gap-1.5 rounded-full border border-dashed border-line px-3.5 py-[7px] text-[13px] font-medium text-muted hover:border-brand hover:text-brand">
          <Icon src={icons.plus} size={14} />Add
        </button>
        {data.skills.length > 0 && (
          <>
            <span className="ml-2 text-[13px] font-semibold text-muted">Skills</span>
            {data.skills.map((sk) => (
              <span key={sk} className="rounded-full bg-chip px-3 py-[7px] text-[13px] font-medium text-ink">{sk}</span>
            ))}
          </>
        )}
      </div>

      <div className="flex flex-col justify-between gap-3 lg:flex-row lg:items-center">
        <TypeTabs counts={data.counts_by_type} total={data.total_matches} value={type}
          onChange={(t) => { setType(t); setLimit(PAGE); }} />
        <div className="flex gap-2.5">
          {days > 1 && (
            <Dropdown label="Day" value={day} onChange={(v) => { setDay(v); setLimit(PAGE); }}
              options={[{ value: "", label: "All days" },
                ...Array.from({ length: days }, (_, i) => ({ value: String(i + 1), label: `Day ${i + 1}` }))]} />
          )}
          <Dropdown label="Sort" value={sort} onChange={setSort} options={SORTS} />
        </div>
      </div>

      {q && (
        <p className="text-sm text-muted">
          Results for “{q}” ·{" "}
          <button type="button" className="font-semibold text-brand" onClick={() => setParams({})}>Clear search</button>
        </p>
      )}

      {!best ? (
        <div className="rounded-xl border border-dashed border-line bg-white p-10 text-center text-sm text-muted">
          No sessions match these filters. Try another type or day, or add more interests.
        </div>
      ) : (
        <>
          <h2 className="text-lg font-bold text-ink">Best Match</h2>
          <BestMatchCard session={best} registered={actions.registered.has(best.session_id)}
            scheduled={actions.scheduled.has(best.session_id)} onRegister={() => actions.register(best)}
            onSchedule={() => actions.schedule(best)} onOpen={() => setDetails(best)} />

          {data.recommendations.length > 0 && (
            <>
              <SectionTitle title="Recommended Sessions"
                subtitle={sort === "best_match" ? "Sorted by match score" : sort === "time" ? "Sorted by time" : "Sorted by popularity"}
                right={<span className="text-[13px] font-medium text-muted">
                  Showing {data.recommendations.length} of {data.total_recommendations}
                </span>} />
              <div className="grid gap-6 md:grid-cols-2 xl:grid-cols-3">
                {data.recommendations.map((s) => (
                  <EventCard key={s.session_id} {...cardProps(s)} badge={`${s.match_score}% match`} highlight={s.why} />
                ))}
              </div>
              {data.total_recommendations > data.recommendations.length && (
                <Button variant="secondary" className="self-center" onClick={() => setLimit(100)}>
                  Show all {data.total_recommendations}
                </Button>
              )}
            </>
          )}
        </>
      )}

      <BrowseEvents />

      <p className="flex items-center gap-2 text-xs text-muted">
        <Icon src={icons.info} size={14} />
        Note: match score is calculated from your interests, skills, category and views/saves.
      </p>
      {modals}
    </div>
  );
}
