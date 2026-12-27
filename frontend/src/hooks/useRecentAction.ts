import { useEffect, useRef, useState } from "react";

/** How long one action (a page turned, a message sent) keeps study time counting. */
export const RECENT_ACTION_SECONDS = 180;

/**
 * True for a while after `signal` last changed. Pages use it so that study time counts
 * only around real actions: a page turned in the reader, a message sent to the mentor.
 * Leaving one page open, or a chat window untouched, stops counting after the window.
 *
 * `startActive` decides whether opening the page counts as the first action.
 */
export function useRecentAction(signal: unknown, startActive = true, windowSeconds = RECENT_ACTION_SECONDS): boolean {
  const [recent, setRecent] = useState(startActive);
  const first = useRef(true);

  useEffect(() => {
    if (first.current) {
      first.current = false;
      if (!startActive) return;
    }
    setRecent(true);
    const timer = setTimeout(() => setRecent(false), windowSeconds * 1000);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [signal, windowSeconds]);

  return recent;
}
