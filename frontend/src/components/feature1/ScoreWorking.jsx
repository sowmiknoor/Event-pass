// Shows how a Feature 1 match score was calculated, so every percentage can be checked by hand.
export default function ScoreWorking({ session, compact = false }) {
  const ex = session.score_explained;
  if (!ex) return null;
  if (compact) {
    return (
      <p className="text-[12px] leading-[17px] text-muted" title={`${ex.category} · ${ex.views_saves}`}>
        {ex.interest_match} · {ex.formula}
      </p>
    );
  }
  return (
    <div className="flex flex-col gap-1 rounded-[10px] bg-canvas px-3 py-2 text-[12px] leading-[17px] text-muted">
      <span><b className="text-ink">Interests:</b> {ex.interest_match}</span>
      <span><b className="text-ink">Topic area:</b> {ex.category}</span>
      <span><b className="text-ink">Views, saves, registrations:</b> {ex.views_saves}</span>
      <span className="font-mono text-ink">{ex.formula}</span>
    </div>
  );
}
