import { useEffect, useRef, useState } from "react";
import { createListener, type ListenerEvents } from "@/lib/voiceChat";

/** One microphone listener for a component; the handlers always see the latest state, and leaving closes the mic. */
export function useListener(events: ListenerEvents) {
  const latest = useRef(events);
  latest.current = events;
  const [listener] = useState(() => createListener(() => latest.current));
  useEffect(() => () => listener.cancel(), [listener]);
  return listener;
}
