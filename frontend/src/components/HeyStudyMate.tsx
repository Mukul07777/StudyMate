import { useQueryClient } from "@tanstack/react-query";
import { Mic, MicOff, Play, Square } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Markdown } from "@/components/Markdown";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/primitives";
import { api } from "@/lib/api";
import { speak, stopSpeaking } from "@/lib/readAloud";
import { useListener } from "@/lib/useListener";
import { cn } from "@/lib/utils";
import { canListen } from "@/lib/voiceChat";
import { parseLectureCommand, parseWake, tidyFillers } from "@/lib/voiceCommands";

/* Doubts by voice, during a lecture: "Hey StudyMate" -> ask aloud -> hear the answer -> "continue". */

type Phase = "off" | "waiting" | "asking" | "thinking" | "answer";
const SILENCE_MS = 2500;  // this long without a new word and the doubt is sent

export function HeyStudyMate({ sessionId, pauseLecture, resumeLecture }: {
  sessionId: number;
  /** pauses the video if StudyMate plays it; returns whether it did. Absent: the video is somewhere else. */
  pauseLecture?: () => boolean;
  resumeLecture?: () => void;
}) {
  const qc = useQueryClient();
  const [phase, setPhaseState] = useState<Phase>("off");
  const [question, setQuestion] = useState("");
  const [interim, setInterim] = useState("");
  const [answer, setAnswer] = useState("");
  const [source, setSource] = useState("");
  const [error, setError] = useState("");
  const [speaking, setSpeaking] = useState(false);
  const phaseRef = useRef<Phase>("off");
  const asked = useRef("");
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const turn = useRef(0);       // replies and speech from an earlier doubt are ignored
  const weStopped = useRef(false);
  const history = useRef<{ role: "user" | "assistant"; content: string }[]>([]);

  const setPhase = (p: Phase) => { phaseRef.current = p; setPhaseState(p); };

  const listener = useListener({
    onFinal(phrase) {
      if (!phrase) return;
      const now = phaseRef.current;
      if (now === "waiting" || now === "answer") {
        const wake = parseWake(phrase);
        if (wake) return startDoubt(wake.rest);
        if (now === "answer" && parseLectureCommand(phrase)) carryOn();
        return;
      }
      if (now !== "asking") return;
      if (!asked.current && parseLectureCommand(phrase)) return carryOn();
      add(parseWake(phrase)?.rest ?? phrase);
    },
    onInterim(text) {
      setInterim(phaseRef.current === "asking" ? text : "");
      if (text && phaseRef.current === "asking") clearTimeout(timer.current);  // still talking
      else if (!text && asked.current && phaseRef.current === "asking") arm();
    },
    onState() {},
    onError(message) { setError(message); setPhase("off"); },
  });

  const listen = () => listener.start("en-IN");

  /** Speaks with the microphone closed, then listens again. */
  const say = (text: string) => {
    const mine = turn.current;
    listener.cancel();
    setSpeaking(true);
    speak(text, "hey-studymate", () => {
      if (mine !== turn.current) return;
      setSpeaking(false);
      if (phaseRef.current !== "off") listen();
    });
  };

  function arm() {
    clearTimeout(timer.current);
    timer.current = setTimeout(() => void send(), SILENCE_MS);
  }

  function add(words: string) {
    asked.current = `${asked.current} ${tidyFillers(words)}`.trim();
    setQuestion(asked.current);
    if (asked.current) arm();
  }

  function startDoubt(rest: string) {
    turn.current += 1;
    stopSpeaking();
    setSpeaking(false);
    weStopped.current = (pauseLecture?.() ?? false) || weStopped.current;
    asked.current = "";
    setQuestion(""); setAnswer(""); setError(""); setSource("");
    setPhase("asking");
    if (rest.split(" ").filter(Boolean).length >= 3) add(rest);  // the doubt came in the same breath
    else { add(rest); clearTimeout(timer.current); say("Yes? Ask your doubt."); }
  }

  async function send() {
    const q = asked.current.trim();
    if (!q || phaseRef.current !== "asking") return;
    const mine = ++turn.current;
    listener.cancel();
    setPhase("thinking");
    try {
      const res = await api.askStream({ question: q, session_id: sessionId, mode: "simple", history: history.current.slice(-6) },
        (sofar) => { if (mine === turn.current) setAnswer(sofar); });
      if (mine !== turn.current) return;
      history.current.push({ role: "user", content: q }, { role: "assistant", content: res.answer });
      setAnswer(res.answer); setSource(res.source);
      setPhase("answer");
      qc.invalidateQueries({ queryKey: ["doubts", sessionId] });
      qc.invalidateQueries({ queryKey: ["usage"] });
      say(res.answer);
    } catch (e) {
      if (mine !== turn.current) return;
      setError(e instanceof Error ? e.message : "Couldn't get an answer. Ask again.");
      setPhase("answer");
      listen();
    }
  }

  function quiet() {
    turn.current += 1;
    clearTimeout(timer.current);
    stopSpeaking();
    setSpeaking(false);
    setQuestion(""); setAnswer(""); setInterim(""); setError("");
    asked.current = "";
    if (weStopped.current) resumeLecture?.();
    weStopped.current = false;
  }

  function carryOn() {
    listener.cancel();
    quiet();
    setPhase("waiting");
    listen();
  }

  function switchOff() {
    setPhase("off");
    listener.cancel();
    quiet();
  }

  useEffect(() => () => { phaseRef.current = "off"; turn.current += 1; clearTimeout(timer.current); stopSpeaking(); }, []);

  if (!canListen()) return null;
  const on = phase !== "off";
  return (
    <Card className={cn("p-4", on && "border-accent/50")} data-testid="hey">
      <div className="flex flex-wrap items-center gap-3">
        <div className={cn("grid h-9 w-9 shrink-0 place-items-center rounded-xl", on ? "bg-accent text-accent-fg" : "bg-accent-soft text-accent")}>
          <Mic className="h-4 w-4" />
        </div>
        <div className="min-w-0 flex-1 basis-52">
          <div className="text-sm font-semibold">Say “Hey StudyMate” to ask a doubt</div>
          <div className="text-xs text-muted" aria-live="polite">
            {phase === "off" ? "Turn it on, then just talk when you're stuck."
              : phase === "waiting" ? "Listening for “Hey StudyMate” or “Stop StudyMate”."
              : phase === "asking" ? "Ask your doubt. It's sent when you stop talking."
              : phase === "thinking" ? "Thinking…"
              : speaking ? "Answering…" : "Say “continue” to carry on, or “Hey StudyMate” for another doubt."}
          </div>
        </div>
        <Button size="sm" variant={on ? "secondary" : "primary"} aria-pressed={on}
          onClick={() => { if (on) return switchOff(); setError(""); setPhase("waiting"); listen(); }}
          icon={on ? <MicOff className="h-3.5 w-3.5" /> : <Mic className="h-3.5 w-3.5" />}>
          {on ? "Turn off" : "Turn on"}
        </Button>
      </div>
      <p className="mt-2 text-[11.5px] leading-relaxed text-muted">
        {pauseLecture ? "The video pauses while you ask." : "StudyMate can't pause a video in another tab: pause it there first."}
        {" "}Headphones help, so the lecture isn't heard as your question.
      </p>
      {(question || interim) && phase !== "off" && (
        <p className="mt-3 rounded-lg bg-bg-soft px-3 py-2 text-sm">You: {question} <span className="italic text-muted">{interim}</span></p>
      )}
      {answer && (
        <div className="mt-3 max-h-72 overflow-y-auto rounded-lg border border-line bg-bg-soft px-3 py-2">
          <Markdown className="text-[13.5px]">{answer}</Markdown>
          {source === "offline" && <p className="mt-2 text-xs text-warn">Offline answer: no AI key is set, or the AI is busy.</p>}
        </div>
      )}
      {error && <p role="alert" className="mt-2 text-xs text-bad">{error}</p>}
      {(phase === "answer" || phase === "asking") && (
        <div className="mt-3 flex flex-wrap gap-2">
          {speaking && <Button size="sm" variant="ghost" onClick={() => stopSpeaking()} icon={<Square className="h-3.5 w-3.5" />}>Stop reading</Button>}
          <Button size="sm" variant="secondary" onClick={carryOn} icon={<Play className="h-3.5 w-3.5" />}>Continue the lecture</Button>
        </div>
      )}
    </Card>
  );
}
