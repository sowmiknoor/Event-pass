// Real-time helpers. EventPass is time-dependent (countdowns, "happening now", seats left,
// new notices), so screens must never show a stale picture:
//   useLiveRefresh(load)  re-fetches from the server every minute and whenever the tab
//                         becomes visible / focused again
//   useNow()              the current time, ticking every 30 s, for countdowns rendered
//                         between two fetches
import { useEffect, useState } from "react";

export function useLiveRefresh(refresh, ms = 60_000) {
  useEffect(() => {
    const tick = () => { if (document.visibilityState === "visible") refresh(); };
    const id = setInterval(tick, ms);
    document.addEventListener("visibilitychange", tick);
    window.addEventListener("focus", tick);
    return () => {
      clearInterval(id);
      document.removeEventListener("visibilitychange", tick);
      window.removeEventListener("focus", tick);
    };
  }, [refresh, ms]);
}

export function useNow(ms = 30_000) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), ms);
    return () => clearInterval(id);
  }, [ms]);
  return now;
}
