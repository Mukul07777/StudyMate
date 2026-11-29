import { Mic, MicOff } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { speak, stopSpeaking } from "@/lib/readAloud";
import { useListener } from "@/lib/useListener";
import { cn } from "@/lib/utils";
import { canListen } from "@/lib/voiceChat";
import { parseAnswerCommand, type VoiceCommand } from "@/lib/voiceCommands";

/** Take a test by talking. `onCommand` does what was said and returns a few words saying so. */
export function VoiceAnswers({ onCommand, read, questionKey, options, numeric, paused, hint, className }: {
  onCommand: (command: VoiceCommand) => string;
  /** the question and its choices, read when the student says "read the question" */
  read: () => string;
  questionKey: string | number;
  options: number;
  numeric?: boolean;
  /** another microphone is needed (a spoken written answer): stop listening for commands meanwhile */
  paused?: boolean;
  hint: string;
  className?: string;
}) {
  const [on, setOn] = useState(false);
  const [heard, setHeard] = useState("");
  const [did, setDid] = useState("");
  const [error, setError] = useState("");
  const wanted = useRef(false);
  wanted.current = on && !paused;
  const reading = useRef(0);

  const listener = useListener({
    onFinal(phrase) {
      if (!phrase) return;
      setHeard(phrase);
      const command = parseAnswerCommand(phrase, options, numeric);
      if (!command) return setDid("");
      if (command.kind === "read") return readOut();
      setDid(onCommand(command));
    },
    onInterim() {},
    onState() {},
    onError(message) { setError(message); setOn(false); },
  });

  function readOut() {
    const turn = ++reading.current;
    listener.cancel();  // never hear our own voice
    setDid("Reading the question…");
    speak(read(), "voice-answers", () => {
      if (turn !== reading.current) return;
      setDid("");
      if (wanted.current) listener.start("en-IN");
    });
  }

  useEffect(() => {
    if (on && !paused) { setError(""); listener.start("en-IN"); }
    else listener.cancel();
  }, [on, paused, listener]);
  // a new question: stop reading the old one
  useEffect(() => {
    setHeard(""); setDid("");
    return () => { reading.current += 1; stopSpeaking(); if (wanted.current) setTimeout(() => wanted.current && listener.start("en-IN")); };
  }, [questionKey, listener]);
  useEffect(() => () => { wanted.current = false; reading.current += 1; stopSpeaking(); }, []);

  if (!canListen()) return null;
  return (
    <div className={cn("rounded-xl border px-4 py-3", on ? "border-accent/50 bg-accent-soft" : "border-line bg-bg-soft", className)}>
      <div className="flex flex-wrap items-center gap-3">
        <Button size="sm" variant={on ? "primary" : "secondary"} aria-pressed={on}
          onClick={(e) => { e.currentTarget.blur(); if (on) { reading.current += 1; stopSpeaking(); } setOn(!on); }}
          icon={on ? <MicOff className="h-3.5 w-3.5" /> : <Mic className="h-3.5 w-3.5" />}>
          {on ? "Stop voice" : "Answer by voice"}
        </Button>
        <p className="min-w-0 flex-1 basis-48 text-xs leading-relaxed text-muted">
          {!on ? "Take this test by talking, no typing or tapping."
            : paused ? "Use “Speak your answer” below for this one."
            : hint}
        </p>
      </div>
      {on && !paused && (heard || did) && (
        <p className="mt-2 text-xs text-fg-soft" aria-live="polite">
          {heard && <>Heard: “{heard}”</>}{did && <span className="ml-2 font-semibold text-fg">{did}</span>}
        </p>
      )}
      {error && <p role="alert" className="mt-2 text-xs text-bad">{error}</p>}
    </div>
  );
}
