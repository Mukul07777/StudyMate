import { Check, Copy, Download, Loader2, Mic, Moon, RotateCcw, Square, Sun } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { Logo } from "@/components/common";
import { Button } from "@/components/ui/button";
import { canListen, createListener, hush, speak, splitSendPhrase } from "@/lib/voiceChat";
import { cn } from "@/lib/utils";
import { tidyFillers } from "@/lib/voiceCommands";
import { useAuth } from "@/stores/auth";
import { useTheme } from "@/stores/theme";

/* Speak & debate: say a long answer, defend it against three challenges, leave with it written down.
   Open to everyone at /debate, and inside the app at /app/debate. */

interface Topic { id: string; subject: string; question: string }
interface Turn { who: "student" | "bot"; text: string; point_id?: string | null }
interface Config { ai: boolean; rounds: number; topics: Topic[] }
interface Move { reply: string; done: boolean; point_id: string | null; round: number; rounds: number; notice: string | null }
interface Report {
  score: number; score_label: string; strengths: string[]; gaps: string[]; written_answer: string;
  mode: "ai" | "practice"; notice: string | null;
}
type Screen = "setup" | "debate" | "report";
type Lang = "en-IN" | "hi-IN";

async function call<T>(path: string, body?: unknown): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api/debate/${path}`, body
      ? { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) }
      : undefined);
  } catch {
    throw new Error("Can't reach StudyMate. Check your connection and try again.");
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Something went wrong. Try again.");
  return data as T;
}

export default function Debate({ embedded = false }: { embedded?: boolean }) {
  const [config, setConfig] = useState<Config | null>(null);
  const [screen, setScreen] = useState<Screen>("setup");
  const [topic, setTopic] = useState<Topic | null>(null);
  const [turns, setTurns] = useState<Turn[]>([]);
  const [lang, setLang] = useState<Lang>("en-IN");
  const [handsFree, setHandsFree] = useState(true);
  const [answer, setAnswer] = useState("");
  const [interim, setInterim] = useState("");
  const [listening, setListening] = useState<"answer" | "own" | null>(null);
  const [own, setOwn] = useState("");
  const [busy, setBusy] = useState(false);
  const [finished, setFinished] = useState(false);
  const [round, setRound] = useState(0);
  const [report, setReport] = useState<Report | null>(null);
  const [written, setWritten] = useState("");
  const [error, setError] = useState("");
  const [copied, setCopied] = useState(false);

  // a reply that arrives after the student left that debate is ignored
  const session = useRef(0);
  const answerRef = useRef("");
  const target = useRef<"answer" | "own">("answer");
  const sendRef = useRef<() => void>(() => {});
  const end = useRef<HTMLDivElement>(null);

  const write = useCallback((text: string) => { answerRef.current = text; setAnswer(text); }, []);

  const handlers = useRef({
    onFinal: (phrase: string) => {
      if (!phrase) return;
      if (target.current === "own") return setOwn((before) => `${before} ${phrase}`.trim());
      const { text, send } = splitSendPhrase(`${answerRef.current} ${tidyFillers(phrase)}`.trim());
      write(text);
      if (send) sendRef.current();
    },
    onInterim: (text: string) => setInterim(text),
    onState: (on: boolean) => setListening(on ? target.current : null),
    onError: (message: string) => setError(message),
  });
  const [listener] = useState(() => createListener(() => handlers.current));

  const listen = useCallback((what: "answer" | "own", language: Lang) => {
    target.current = what;
    setError("");
    listener.start(language);
  }, [listener]);

  useEffect(() => {
    call<Config>("config").then(setConfig).catch((e: Error) => setError(e.message));
    return () => { session.current += 1; listener.cancel(); hush(); };
  }, [listener]);
  useEffect(() => { end.current?.scrollIntoView({ behavior: "smooth", block: "nearest" }); }, [turns.length]);

  const start = (chosen: Topic) => {
    const id = ++session.current;
    listener.cancel();
    setTopic(chosen); setTurns([]); write(""); setReport(null); setError("");
    setBusy(false); setFinished(false); setRound(0); setScreen("debate");
    if (handsFree) speak(chosen.question, lang, () => { if (id === session.current) listen("answer", lang); });
  };

  const leave = () => {
    session.current += 1;
    listener.cancel(); hush();
    setBusy(false); setError(""); setScreen("setup");
  };

  const payload = (list: Turn[]) => ({ topic_id: topic!.id, question: topic!.question, lang, turns: list });

  const finish = async (list: Turn[]) => {
    const id = session.current;
    listener.cancel(); hush();
    // words spoken but not yet sent still count; the transcript must end on the student's turn
    const draft = finished ? "" : answerRef.current.trim();
    const all: Turn[] = draft ? [...list, { who: "student", text: draft }] : [...list];
    while (all.length && all[all.length - 1].who === "bot") all.pop();
    if (!all.length) return setError("Give your answer first, then ask for the report.");
    setBusy(true); setError("");
    try {
      const result = await call<Report>("report", payload(all));
      if (id !== session.current) return;
      setReport(result); setWritten(result.written_answer); setScreen("report");
      window.scrollTo(0, 0);
    } catch (e) {
      if (id === session.current) setError((e as Error).message);
    } finally {
      if (id === session.current) setBusy(false);
    }
  };

  const send = async () => {
    const text = answerRef.current.trim();
    if (!text || busy || finished || !topic) return;
    const id = session.current;
    listener.cancel(); hush();
    const said: Turn[] = [...turns, { who: "student", text }];
    setTurns(said); write(""); setBusy(true); setError("");
    try {
      const move = await call<Move>("turn", payload(said));
      if (id !== session.current) return;
      listener.cancel();  // in case the mic was opened while the opponent was thinking
      setTurns([...said, { who: "bot", text: move.reply, point_id: move.point_id }]);
      if (move.notice) setError(move.notice);
      setRound(move.round);
      setBusy(false);
      if (move.done) {
        setFinished(true);
        speak(move.reply, lang);
        return;
      }
      speak(move.reply, lang, () => { if (id === session.current && handsFree) listen("answer", lang); });
    } catch (e) {
      if (id !== session.current) return;
      setTurns(turns); write(text); setBusy(false);  // nothing the student said is lost
      setError((e as Error).message);
    }
  };
  sendRef.current = () => void send();

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(written);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      setError("Couldn't copy. Select the text and copy it yourself.");
    }
  };

  const download = () => {
    const link = document.createElement("a");
    link.href = URL.createObjectURL(new Blob([`${topic?.question}\n\n${written}\n`], { type: "text/plain;charset=utf-8" }));
    link.download = "studymate-answer.txt";
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  };

  const voice = canListen();
  const words = answer.trim() ? answer.trim().split(/\s+/).length : 0;
  const field = "w-full rounded-xl border border-line bg-panel px-3.5 py-3 text-sm leading-relaxed text-fg outline-none focus:border-accent";

  return (
    <div className={cn(!embedded && "min-h-dvh")}>
      {!embedded && <PublicHeader />}
      <div className="mx-auto max-w-3xl px-4 py-8 sm:px-6">
        {screen === "setup" && (
          <section data-testid="setup">
            <div className="eyebrow">Speak & debate</div>
            <h1 className="display-caps mt-5 text-[34px] sm:text-[48px]">Don't write it. Argue it.</h1>
            <p className="mt-4 max-w-2xl text-base leading-relaxed text-fg-soft">
              Speak your long answer. StudyMate pushes back, you defend it, and you leave with a stronger idea and the
              answer written down.
            </p>
            {config && !config.ai && (
              <p className="mt-4 rounded-xl border border-line bg-panel px-4 py-3 text-sm text-fg-soft">
                Practice mode: AI key not set. You can still debate the questions below; set GEMINI_API_KEY for an AI opponent.
              </p>
            )}
            {!voice && (
              <p className="mt-4 rounded-xl border border-line bg-panel px-4 py-3 text-sm text-fg-soft">
                This browser has no speech recognition. Open StudyMate in Chrome to speak; you can still type here.
              </p>
            )}
            <div className="mt-6 flex flex-wrap items-center gap-5 text-sm text-fg">
              <label className="flex items-center gap-2">I'll speak in
                <select value={lang} onChange={(e) => setLang(e.target.value as Lang)}
                  className="rounded-lg border border-line bg-panel px-3 py-2">
                  <option value="en-IN">English / Hinglish</option>
                  <option value="hi-IN" disabled={!config?.ai}>हिन्दी{config?.ai ? "" : " (needs AI key)"}</option>
                </select>
              </label>
              <label className="flex items-center gap-2">
                <input type="checkbox" checked={handsFree} onChange={(e) => setHandsFree(e.target.checked)} />
                Hands-free: open the mic after StudyMate speaks
              </label>
            </div>

            <h2 className="mt-9 text-base font-semibold text-fg">Pick a question to defend</h2>
            <div className="mt-3 grid gap-3 sm:grid-cols-2">
              {config?.topics.map((t) => (
                <button key={t.id} type="button" onClick={() => start(t)} data-testid="topic"
                  className="lift rounded-2xl border border-line bg-panel p-4 text-left">
                  <span className="text-[11px] font-semibold uppercase tracking-widest text-muted">{t.subject}</span>
                  <span className="mt-1.5 block text-sm font-medium leading-relaxed text-fg">{t.question}</span>
                </button>
              ))}
            </div>

            <h2 className="mt-9 text-base font-semibold text-fg">Or bring your own</h2>
            <form className="mt-3 flex flex-wrap gap-2" onSubmit={(e) => {
              e.preventDefault();
              if (own.trim()) start({ id: "own", subject: "Your question", question: own.trim() });
            }}>
              <input value={own} onChange={(e) => setOwn(e.target.value)} maxLength={300} data-testid="own"
                placeholder="Say or type your question" aria-label="Your own question" className={cn(field, "min-w-52 flex-1")} />
              {voice && (
                <Button type="button" variant="ghost"
                  onClick={() => (listening === "own" ? listener.stop() : listen("own", lang))}>
                  <Mic className="h-4 w-4" />{listening === "own" ? "Stop" : "Speak"}
                </Button>
              )}
              <Button type="submit" variant="primary">Start</Button>
            </form>
          </section>
        )}

        {screen === "debate" && topic && (
          <section data-testid="debate">
            <button type="button" onClick={leave} className="link-line inline-flex min-h-11 items-center text-sm">All questions</button>
            <p className="mt-2 text-sm font-semibold text-muted" aria-live="polite">
              {finished ? "Debate finished" : round ? `Challenge ${round} of ${config?.rounds}` : "Your opening answer"}
            </p>
            <h1 className="mt-2 text-2xl font-semibold leading-snug text-fg">{topic.question}</h1>

            <ol className="mt-6 grid gap-3" aria-live="polite">
              {turns.map((t, i) => (
                <li key={i} data-who={t.who}
                  className={cn("rounded-2xl border border-line px-4 py-3", t.who === "bot" ? "mr-6 bg-elev-2" : "ml-6 bg-panel")}>
                  <strong className="text-xs uppercase tracking-widest text-muted">{t.who === "bot" ? "StudyMate" : "You"}</strong>
                  <p className="mt-1 whitespace-pre-wrap text-sm leading-relaxed text-fg">{t.text}</p>
                </li>
              ))}
            </ol>
            <div ref={end} />
            {busy && <p className="mt-4 flex items-center gap-2 text-sm text-muted"><Loader2 className="h-4 w-4 animate-spin" />Thinking…</p>}

            {finished ? (
              <Button variant="primary" size="lg" className="mt-6" disabled={busy} onClick={() => void finish(turns)}>See my report</Button>
            ) : (
              <div className="mt-6 grid gap-3">
                <button type="button" disabled={!voice || busy} aria-pressed={listening === "answer"} data-testid="mic"
                  onClick={() => (listening === "answer" ? listener.stop() : listen("answer", lang))}
                  className={cn("mx-auto flex items-center gap-3 rounded-full px-8 py-4 text-lg font-semibold transition disabled:opacity-50",
                    listening === "answer" ? "bg-bad text-white" : "bg-fg text-bg")}>
                  {listening === "answer" ? <><Square className="h-4 w-4 fill-current" />Listening… tap to pause</>
                    : <><Mic className="h-5 w-5" />{voice ? "Tap and speak" : "Voice not available"}</>}
                </button>
                <label htmlFor="debate-answer" className="text-sm font-medium text-fg">
                  {round ? "Defend your answer" : "Say your full answer, as long as you like"}
                </label>
                <textarea id="debate-answer" rows={6} value={answer} onChange={(e) => write(e.target.value)} maxLength={6000}
                  placeholder="Your words appear here. Fix anything that was misheard." className={field} />
                <p className="min-h-5 text-sm italic text-muted">{interim}</p>
                <div className="flex flex-wrap items-center justify-between gap-3 text-sm text-muted">
                  <span>{words} word{words === 1 ? "" : "s"}</span>
                  <span>Say “that's my answer” to send</span>
                  <Button variant="primary" disabled={busy || !words} onClick={() => void send()}>Send</Button>
                </div>
                <button type="button" disabled={busy} onClick={() => void finish(turns)}
                  className="link-line mx-auto inline-flex min-h-11 items-center text-sm">End the debate and get my report</button>
              </div>
            )}
          </section>
        )}

        {screen === "report" && report && topic && (
          <section data-testid="report">
            <h1 className="display-caps text-[30px] sm:text-[40px]">Your report</h1>
            <p className="mt-4 text-fg-soft">
              <span className="mr-3 text-5xl font-semibold text-fg" data-testid="score">{report.score}%</span>{report.score_label}
            </p>
            <div className="mt-6 grid gap-4 sm:grid-cols-2">
              <List title="What held up" items={report.strengths} empty="Nothing landed yet. Try again and give reasons." />
              <List title="Strengthen next" items={report.gaps} empty="No gaps found." />
            </div>
            <label htmlFor="debate-written" className="mt-8 block text-base font-semibold text-fg">Your answer, written down</label>
            <textarea id="debate-written" rows={12} value={written} onChange={(e) => setWritten(e.target.value)} className={cn(field, "mt-3")} />
            <p className="mt-2 text-sm text-muted">
              {report.mode === "ai" ? "Written by AI from your spoken words. Check it before you use it."
                : `${report.notice ?? "Practice mode."} It checks which ideas you mentioned, not whether they are correct. Your answer is tidied, not rewritten.`}
            </p>
            <div className="mt-5 flex flex-wrap gap-3">
              <Button variant="primary" onClick={() => void copy()}>
                {copied ? <Check className="h-4 w-4" /> : <Copy className="h-4 w-4" />}{copied ? "Copied" : "Copy answer"}
              </Button>
              <Button variant="ghost" onClick={download}><Download className="h-4 w-4" />Download</Button>
              <Button variant="ghost" onClick={() => start(topic)}><RotateCcw className="h-4 w-4" />Debate this again</Button>
              <Button variant="ghost" onClick={leave}>New question</Button>
            </div>
          </section>
        )}

        {error && <p role="alert" className="mt-5 rounded-xl border border-line bg-panel px-4 py-3 text-sm text-bad">{error}</p>}
        <p className="mt-10 text-xs text-muted">
          Speech is turned into text by your browser's recognition service. Speak & debate stores no audio and no transcripts.
        </p>
      </div>
    </div>
  );
}

function List({ title, items, empty }: { title: string; items: string[]; empty: string }) {
  return (
    <div className="rounded-2xl border border-line bg-panel p-4">
      <h2 className="text-sm font-semibold text-fg">{title}</h2>
      <ul className="mt-2 list-disc space-y-1.5 pl-5 text-sm leading-relaxed text-fg-soft">
        {(items.length ? items : [empty]).map((item) => <li key={item}>{item}</li>)}
      </ul>
    </div>
  );
}

function PublicHeader() {
  const token = useAuth((s) => s.token);
  const { theme, toggle } = useTheme();
  return (
    <header className="flex items-center justify-between gap-3 border-b border-line px-4 py-3 sm:px-8">
      <Link to="/" aria-label="StudyMate home" className="inline-flex min-h-10 items-center"><Logo /></Link>
      <nav aria-label="Main" className="flex items-center gap-1 sm:gap-3">
        <Link to="/" className="link-line inline-flex min-h-10 items-center text-sm">Home</Link>
        <Button variant="ghost" size="icon-sm" onClick={toggle} aria-label={theme === "dark" ? "Switch to light" : "Switch to dark"}>
          {theme === "dark" ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
        </Button>
        <Link to={token ? "/app" : "/signup"}><Button variant="primary" size="sm">{token ? "Open app" : "Sign up"}</Button></Link>
      </nav>
    </header>
  );
}
