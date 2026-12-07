// Date/time helpers that work in the EVENT's time zone (e.g. Asia/Dhaka), not the
// viewer's browser zone, so an organizer abroad still enters "10:00" Dhaka time.

const PARTS = { year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit" };

/** Milliseconds the zone is ahead of UTC at `date`. */
function offsetMs(date, timeZone) {
  const p = Object.fromEntries(
    new Intl.DateTimeFormat("en-US", { ...PARTS, timeZone, hourCycle: "h23" })
      .formatToParts(date).map((x) => [x.type, x.value]),
  );
  return Date.UTC(p.year, p.month - 1, p.day, p.hour, p.minute, p.second) - date.getTime();
}

/** ISO instant -> "YYYY-MM-DDTHH:mm" wall-clock time in `timeZone` (for <input type="datetime-local">). */
export function toZonedInput(iso, timeZone) {
  if (!iso) return "";
  const d = new Date(iso);
  return new Date(d.getTime() + offsetMs(d, timeZone)).toISOString().slice(0, 16);
}

/** "YYYY-MM-DDTHH:mm" wall-clock time in `timeZone` -> ISO instant (UTC). */
export function fromZonedInput(value, timeZone) {
  if (!value) return null;
  const [date, time] = value.split("T");
  const [y, m, d] = date.split("-").map(Number);
  const [hh, mm] = time.split(":").map(Number);
  const guess = Date.UTC(y, m - 1, d, hh, mm);
  // Two passes handle the rare case where the guess sits on a DST change.
  let instant = guess - offsetMs(new Date(guess), timeZone);
  instant = guess - offsetMs(new Date(instant), timeZone);
  return new Date(instant).toISOString();
}

/** "14 Dec 2026, 09:00" shown in `timeZone`. */
export function formatInZone(iso, timeZone) {
  return new Date(iso).toLocaleString("en-GB", {
    timeZone, day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit",
  });
}

export const TIMEZONES = [
  "Asia/Dhaka", "Asia/Kolkata", "Asia/Dubai", "Asia/Singapore", "Asia/Tokyo",
  "Europe/London", "Europe/Berlin", "America/New_York", "America/Los_Angeles", "UTC",
];

/** "now", "in 25 min", "in 3 h 10 min", "in 2 days" - same rounding as the backend
 *  (personalization.until_text): round to whole minutes first. */
export function untilText(minutes) {
  const total = Math.round(minutes);
  if (total <= 0) return "now";
  if (total < 60) return `in ${total} min`;
  if (total < 24 * 60) {
    const h = Math.floor(total / 60), m = total % 60;
    return `in ${h} h${m ? ` ${m} min` : ""}`;
  }
  const days = Math.round(total / (24 * 60));
  return `in ${days} day${days !== 1 ? "s" : ""}`;
}
