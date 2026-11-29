import { useMutation, useQuery } from "@tanstack/react-query";
import { ArrowRight, BookmarkCheck, Camera, Check, CornerDownRight, GitBranch, GraduationCap, Layers, Lightbulb, MessageCircle, Send, Sparkles, ThumbsDown, ThumbsUp, X } from "lucide-react";
import { useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { toast } from "sonner";
import { Markdown } from "@/components/Markdown";
import { photoImage } from "@/components/RoughPad";
import { Button } from "@/components/ui/button";
import { Badge, Card, CardHeader, Input } from "@/components/ui/primitives";
import { api, ApiError } from "@/lib/api";
import type { TutorTurn, WorkingCheck } from "@/lib/types";
import { cn } from "@/lib/utils";

const failed = (fallback: string) => (e: unknown) => toast.error(e instanceof ApiError ? e.message : fallback);
const nth = (n: number) => `${n}${n % 10 === 1 && n % 100 !== 11 ? "st" : n % 10 === 2 && n % 100 !== 12 ? "nd" : n % 10 === 3 && n % 100 !== 13 ? "rd" : "th"}`;

export interface WorkingQuestion {
  question: string; options?: string[] | null; answer?: number | null; chosen?: number | null;
  chapterId?: string | null; topic?: string | null; subject?: string | null;
  /** a correct worked solution, when the page has one: the checker compares against it */
  solution?: string | null;
  /** how sure the student said they were when they answered: a gap they were sure of is a blind spot */
  confidence?: "sure" | "unsure" | null;
}

/** "Check my working" for one question: hand it the rough page as a picture, get the checked working back. */
export function useCheckWorking(q: WorkingQuestion | null) {
  return useMutation({
    mutationFn: ({ image, source }: { image: Blob; source: "pad" | "photo" }) => api.checkWorking(image, q ?? { question: "" }, source),
    onError: failed("Couldn't read your working right now. Try again in a minute."),
  });
}

/** "Check my paper working": take or pick a photo of the working on paper, no pad needed. */
export function PhotoCheckButton({ onPhoto, loading, className }: { onPhoto: (image: Blob) => void; loading?: boolean; className?: string }) {
  const input = useRef<HTMLInputElement>(null);
  const picked = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const f = e.target.files?.[0];
    e.target.value = "";
    if (!f) return;
    const image = await photoImage(f);
    if (image) onPhoto(image); else toast.error("That photo is too big. Try again with a smaller one.");
  };
  return (
    <>
      <input ref={input} type="file" accept="image/*" capture="environment" className="hidden" onChange={picked} />
      <Button size="sm" variant="secondary" className={className} loading={loading} onClick={() => input.current?.click()}
        icon={<Camera className="h-3.5 w-3.5" />} title="Take a photo of your working on paper">Check my paper working</Button>
    </>
  );
}

/** One plain sentence on what this mistake says about the student: slip or gap, and how sure they were. */
export function mistakeLine(check: Pick<WorkingCheck, "verdict" | "careless" | "confidence" | "error_type">): string | null {
  if (check.verdict === "right") return check.confidence === "unsure" ? "Right, though you were guessing: read the steps once more so next time you know it." : null;
  if (check.error_type === "incomplete") return "Right so far: finish the working before you trust the answer.";
  if (check.careless) return check.confidence === "sure"
    ? "A slip, not a gap, and you were sure: the idea is there, the hurry isn't. Slow down at this kind of step."
    : "A slip, not a gap: your idea was right.";
  return check.confidence === "sure"
    ? "A gap in the idea, and you were sure: a blind spot. These cost the most marks, so it now leads your weak spots."
    : "A gap in the idea, not a slip: more practice won't fix it, the idea underneath will.";
}

type CardProps = { check: WorkingCheck; onClose?: () => void; className?: string };

/** The checked working: each step read back, the first wrong one marked, slip or gap, the root behind it, and the tutor.
    A new check starts the card afresh; a corrected reading updates it in place. */
export function WorkingCheckCard(props: CardProps) {
  return <CheckedCard key={props.check.id} {...props} />;
}

const ladderStart = (c: WorkingCheck) => Math.max(c.revealed ?? 0, c.hint ? 0 : 1);

function CheckedCard({ check: first, onClose, className }: CardProps) {
  const [check, setCheck] = useState(first);
  // the hint ladder: a nudge first, then what went wrong, then the corrected step (kept, so the help it took is known)
  const [level, setLevel] = useState(() => ladderStart(first));
  // StudyMate misread a step: the student corrects the reading and the same check is judged again, from their text
  const [editing, setEditing] = useState<string[] | null>(null);
  const recheck = useMutation({
    mutationFn: (steps: string[]) => api.workingRecheck(check.id, steps),
    onSuccess: (c) => { setCheck(c); setLevel(ladderStart(c)); setEditing(null); },
    onError: failed("Couldn't check it again right now. Try again in a minute."),
  });
  const climb = (to: number) => { setLevel(to); api.workingReveal(check.id, to).catch(() => undefined); };
  const [asking, setAsking] = useState(false);
  const navigate = useNavigate();
  const trace = useMutation({
    mutationFn: (chapterId: string) => api.gapStart(chapterId),
    onSuccess: (t) => navigate(`/app/roots?trace=${t.id}`),
    onError: failed("Couldn't start the trace right now"),
  });
  const right = check.verdict === "right";
  const wrongAt = check.first_wrong;
  const fp = check.fingerprint;
  const again = check.again;
  const line = mistakeLine(check);
  const added = check.added ?? {};
  const repeated = !!(again && again.times > 1 && !again.trace);

  return (
    <div className={cn("rounded-xl border border-line bg-bg-soft p-4", className)} aria-live="polite">
      <div className="flex items-start gap-2.5">
        <span className={cn("grid h-8 w-8 shrink-0 place-items-center rounded-lg", right ? "bg-ok/15 text-ok" : "bg-bad/15 text-bad")}>
          {right ? <Check className="h-4 w-4" /> : <X className="h-4 w-4" />}
        </span>
        <div className="min-w-0 flex-1">
          <div className="text-[11px] font-semibold uppercase tracking-[0.12em] text-muted">Your working, checked</div>
          <div className="text-[15px] font-semibold">
            {right ? "Every step holds." : wrongAt !== null ? `Step ${wrongAt + 1} is where it went wrong` : check.verdict === "incomplete" ? "Right so far, but it stops early" : "Something went wrong"}
          </div>
          {check.error_label && <Badge tone={check.careless ? "warn" : "bad"} className="mt-1.5">{check.careless ? "Slip" : "Gap"} · {check.error_label}</Badge>}
        </div>
        {onClose && <button type="button" onClick={onClose} className="grid h-8 w-8 shrink-0 place-items-center rounded-lg text-muted hover:bg-elev-2 hover:text-fg" aria-label="Close the check"><X className="h-4 w-4" /></button>}
      </div>

      {editing ? (
        <form className="mt-3 space-y-2" onSubmit={(e) => { e.preventDefault(); recheck.mutate(editing.filter((x) => x.trim())); }}>
          <p className="text-[13px] text-muted">Fix any step StudyMate read wrong, exactly as you wrote it. Maths can stay as typed (x^2, sqrt(3), 30 deg).</p>
          {editing.map((text, i) => (
            <div key={i} className="flex items-center gap-2">
              <span className="grid h-5 w-5 shrink-0 place-items-center rounded-md bg-elev-2 text-[11px] font-semibold text-muted">{i + 1}</span>
              <Input value={text} maxLength={400} aria-label={`Step ${i + 1}`}
                onChange={(e) => setEditing((all) => all && all.map((x, j) => (j === i ? e.target.value : x)))} />
            </div>
          ))}
          <div className="flex flex-wrap gap-2">
            {editing.length < 20 && <Button type="button" size="sm" variant="ghost" onClick={() => setEditing((all) => all && [...all, ""])}>Add a step</Button>}
            <span className="flex-1" />
            <Button type="button" size="sm" variant="secondary" onClick={() => setEditing(null)}>Cancel</Button>
            <Button type="submit" size="sm" variant="primary" loading={recheck.isPending} disabled={!editing.some((x) => x.trim())}>Check again</Button>
          </div>
        </form>
      ) : (
      <ol className="mt-3 space-y-1.5">
        {check.steps.map((s, i) => {
          const isWrong = i === wrongAt, after = wrongAt !== null && i > wrongAt;
          return (
            <li key={i} className={cn("flex items-start gap-2.5 rounded-lg border px-3 py-2 text-[14px]",
              isWrong ? "border-bad/60 bg-bad/10" : after ? "border-line opacity-60" : "border-line bg-panel")}>
              <span className={cn("mt-0.5 grid h-5 w-5 shrink-0 place-items-center rounded-md text-[11px] font-semibold",
                isWrong ? "bg-bad text-white" : s.ok && !after ? "bg-ok/15 text-ok" : "bg-elev-2 text-muted")}>{i + 1}</span>
              <Markdown className="min-w-0 flex-1 [&_p]:m-0">{s.text}</Markdown>
              {isWrong && <span className="shrink-0 text-[11px] font-semibold text-bad">first slip</span>}
              {after && i === wrongAt + 1 && <span className="shrink-0 text-[11px] text-muted">follows from it</span>}
            </li>
          );
        })}
      </ol>
      )}
      {!editing && (
        <div className="mt-1.5 flex flex-wrap items-center gap-2 text-[12.5px] text-muted">
          {check.corrected ? <span>Checked from the steps as you corrected them.</span> : (
            <button type="button" onClick={() => setEditing(check.steps.map((x) => x.text))} className="font-medium text-accent hover:underline">
              Misread a step? Fix what StudyMate read
            </button>
          )}
        </div>
      )}

      {!right && (
        <div className="mt-3 space-y-2">
          {check.hint && (
            <div className="flex gap-2 rounded-lg border border-accent/30 bg-accent-soft px-3 py-2 text-[13.5px]">
              <Lightbulb className="mt-0.5 h-4 w-4 shrink-0 text-accent" /><Markdown className="[&_p]:m-0">{check.hint}</Markdown>
            </div>
          )}
          {check.what_went_wrong && (level >= 1
            ? <Markdown className="text-[14px]">{check.what_went_wrong}</Markdown>
            : <button type="button" onClick={() => climb(1)} className="text-[13px] font-medium text-accent hover:underline">Still stuck? Show what went wrong</button>)}
          {check.fix && (level >= 1 || !check.what_went_wrong) && (level >= 2
            ? <div className="flex gap-2 text-[14px]"><CornerDownRight className="mt-1 h-4 w-4 shrink-0 text-ok" /><Markdown className="[&_p]:m-0">{check.fix}</Markdown></div>
            : <button type="button" onClick={() => climb(2)} className="block text-[13px] font-medium text-accent hover:underline">Tried it? Show the corrected step</button>)}
        </div>
      )}

      {line && (
        <p className="mt-3 text-[13px] text-fg-soft">
          {line}{check.careless && fp.careless_share !== null && fp.mistakes >= 3 && ` ${fp.careless_share}% of the mistakes StudyMate has checked for you are slips like this, so slow down at the ${(fp.kinds.find((k) => k.careless)?.label ?? "arithmetic").toLowerCase().replace(" slip", "")} step.`}
        </p>
      )}

      {check.crowd && !right && (
        <div className="mt-2 rounded-lg border border-line bg-panel px-3 py-2 text-[12.5px] text-fg-soft">
          <span className="font-semibold text-fg">Across StudyMate</span> · {check.crowd.students} students checked their working in {check.chapter?.name ?? "this chapter"}:
          {" "}{check.crowd.kinds.map((k) => `${k.label.toLowerCase()} ${k.share}%`).join(", ")} of mistakes.
          {check.crowd.root && <> The idea most often behind them: <b className="text-fg">{check.crowd.root.idea}</b>{check.crowd.root.cls ? ` (Class ${check.crowd.root.cls})` : ""}.</>}
          {check.crowd.you_too && <> You're not the only one.</>}
        </div>
      )}

      {(added.weak_spot || added.flashcard) && (
        <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-[12.5px] text-muted">
          <BookmarkCheck className="h-3.5 w-3.5 text-ok" aria-hidden />
          {added.weak_spot && <span>Added to your <Link to="/app/weak" className="font-medium text-fg underline-offset-2 hover:underline">weak spots</Link> ({added.weak_spot.chapter})</span>}
          {added.flashcard && <span className="inline-flex items-center gap-1"><Layers className="h-3.5 w-3.5" aria-hidden />Saved as a <Link to="/app/flashcards" className="font-medium text-fg underline-offset-2 hover:underline">flashcard</Link> so it comes back for review</span>}
        </div>
      )}

      {check.root && (
        <div className={cn("mt-3 rounded-xl border p-3", repeated ? "border-bad/50 bg-bad/10" : "border-warn/40 bg-warn/10")}>
          <div className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-[0.12em] text-warn"><GitBranch className="h-3.5 w-3.5" /> The root behind this step</div>
          <div className="mt-1 text-[14.5px] font-semibold">{check.root.idea}</div>
          <div className="text-[12.5px] text-muted">
            {check.root.cls ? `Class ${check.root.cls} · ` : ""}{check.root.name}
            {again && again.times > 1 && <> · <b className="text-fg">the {nth(again.times)} time</b> this root has tripped you</>}
          </div>
          {repeated && <p className="mt-1.5 text-[13px] font-medium">The same earlier idea keeps costing you marks. Fixing it once takes five minutes; skipping it costs marks in every test.</p>}
          <div className="mt-2 flex flex-wrap gap-2">
            {again?.trace ? (
              <Button size="sm" variant="primary" onClick={() => navigate(`/app/roots?trace=${again.trace!.id}`)} icon={<ArrowRight className="h-3.5 w-3.5" />}>
                {again.trace.status === "fixed" ? "Revisit your fix" : "Open your trace"}
              </Button>
            ) : check.chapter && (
              <Button size="sm" variant="primary" loading={trace.isPending} onClick={() => trace.mutate(check.chapter!.id)} icon={<Sparkles className="h-3.5 w-3.5" />}>Fix the root in 5 minutes</Button>
            )}
          </div>
        </div>
      )}
      {!check.root && !right && !check.careless && check.chapter && (
        <div className="mt-3 flex flex-wrap items-center gap-2 text-[13px] text-muted">
          {check.earlier_idea && <span>Looks like <b className="text-fg">{check.earlier_idea}</b> is shaky.</span>}
          <Button size="sm" variant="secondary" loading={trace.isPending} onClick={() => trace.mutate(check.chapter!.id)} icon={<GitBranch className="h-3.5 w-3.5" />}>
            Trace {check.chapter.name} to its root
          </Button>
        </div>
      )}

      {/* keyed on the reading: after "check again" it is a new verdict, and the old answer to "was this right?" is gone */}
      <CheckFeedback key={`${check.id}:${check.steps.map((st) => st.text).join("|")}`} id={check.id} initial={check.feedback ?? null} />

      <div className="mt-3 border-t border-line pt-3">
        {asking ? <TutorChat checkId={check.id} starters={right ? ["Is there a faster way?", "Give me a harder one like this"] : ["Why is this step wrong?", "Explain the idea from scratch", "Give me a similar question"]} />
          : <Button size="sm" variant="ghost" onClick={() => setAsking(true)} icon={<MessageCircle className="h-3.5 w-3.5" />}>Ask the tutor about this step</Button>}
      </div>
    </div>
  );
}

/** "Was this check right?": the student's word, kept on the check. It is a live accuracy figure from real use, and
    each answer is a real handwritten check with a human verdict, the material a better checker is measured on. */
function CheckFeedback({ id, initial }: { id: number; initial: boolean | null }) {
  const [said, setSaid] = useState<boolean | null>(initial);
  const send = (agree: boolean) => {
    const before = said;
    setSaid(agree);
    api.workingFeedback(id, agree).catch(() => { setSaid(before); toast.error("Couldn't save that. Try again."); });
  };
  return (
    <div className="mt-3 flex flex-wrap items-center gap-2 text-[12.5px] text-muted">
      {said === null ? (<>
        <span>Was this check right?</span>
        <button type="button" onClick={() => send(true)} className="inline-flex min-h-8 items-center gap-1 rounded-md border border-line px-2 hover:border-line-strong hover:text-fg"><ThumbsUp className="h-3.5 w-3.5" /> Yes</button>
        <button type="button" onClick={() => send(false)} className="inline-flex min-h-8 items-center gap-1 rounded-md border border-line px-2 hover:border-line-strong hover:text-fg"><ThumbsDown className="h-3.5 w-3.5" /> No</button>
      </>) : (
        <span>{said ? "Thanks: you said this check was right." : "Thanks: you said this check got it wrong. If StudyMate misread a step, fix it above and check again."}
          {" "}<button type="button" onClick={() => setSaid(null)} className="font-medium text-accent hover:underline">Change</button></span>
      )}
    </div>
  );
}

/** The personal tutor: knows the student's root gaps and slips, and the step (``checkId``) or chapter (``chapterId``). */
export function TutorChat({ checkId, chapterId, starters = [], placeholder = "Ask anything about this…" }: {
  checkId?: number; chapterId?: string; starters?: string[]; placeholder?: string;
}) {
  const [turns, setTurns] = useState<TutorTurn[]>([]);
  const [text, setText] = useState("");
  const ask = useMutation({
    mutationFn: (q: string) => api.tutor({ question: q, history: turns, check_id: checkId ?? null, chapter_id: chapterId ?? null }),
    onSuccess: (r, q) => setTurns((t) => [...t, { role: "user", content: q }, { role: "assistant", content: r.answer }]),
    onError: failed("The tutor is busy right now. Try again in a minute."),
  });
  const send = (q: string) => { if (q.trim() && !ask.isPending) { ask.mutate(q.trim()); setText(""); } };

  return (
    <div className="space-y-2.5">
      {turns.map((t, i) => (
        <div key={i} className={cn("flex gap-2", t.role === "user" && "justify-end")}>
          {t.role === "assistant" && <span className="mt-1 grid h-6 w-6 shrink-0 place-items-center rounded-md bg-fg text-bg"><GraduationCap className="h-3.5 w-3.5" /></span>}
          <div className={cn("max-w-[88%] rounded-xl px-3 py-2 text-[14px]", t.role === "user" ? "bg-elev-2" : "border border-line bg-panel")}>
            {t.role === "user" ? t.content : <Markdown className="[&_p:last-child]:mb-0">{t.content}</Markdown>}
          </div>
        </div>
      ))}
      {ask.isPending && <div className="text-[13px] text-muted">The tutor is thinking…</div>}
      {turns.length === 0 && starters.length > 0 && (
        <div className="flex flex-wrap gap-1.5">
          {starters.map((s) => <button key={s} type="button" onClick={() => send(s)} disabled={ask.isPending}
            className="rounded-full border border-line px-3 py-1 text-[12.5px] text-fg-soft hover:border-line-strong hover:text-fg disabled:opacity-50">{s}</button>)}
        </div>
      )}
      <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); send(text); }}>
        <Input value={text} onChange={(e) => setText(e.target.value)} placeholder={placeholder} aria-label="Ask the tutor" maxLength={1500} />
        <Button type="submit" variant="primary" size="icon" loading={ask.isPending} disabled={!text.trim()} aria-label="Send"><Send className="h-4 w-4" /></Button>
      </form>
    </div>
  );
}

/** How the student loses marks, from their checked rough work: careless slips or gaps in ideas. Hidden until there is some. */
export function MistakeFingerprintCard() {
  const { data } = useQuery({ queryKey: ["working-fingerprint"], queryFn: api.workingFingerprint });
  if (!data || data.mistakes === 0) return null;
  const top = data.kinds.slice(0, 5);
  const most = Math.max(...top.map((k) => k.count));
  return (
    <Card>
      <CardHeader title="How you lose marks" icon={<Sparkles className="h-4 w-4" />}
        subtitle={`From the last ${data.checked} solutions StudyMate checked for you`} />
      <div className="px-5 pb-5">
        <div className="flex h-3 overflow-hidden rounded-full bg-elev-2" aria-hidden>
          <div className="bg-warn" style={{ width: `${(100 * data.slips) / data.mistakes}%` }} />
          <div className="bg-bad" style={{ width: `${(100 * data.gaps) / data.mistakes}%` }} />
        </div>
        <p className="mt-2 text-[13.5px]">
          <b>{data.careless_share}%</b> careless slips <span className="text-muted">(the idea was right)</span> · <b>{100 - (data.careless_share ?? 0)}%</b> gaps in an idea
          <span className="text-muted"> {data.slips > data.gaps ? "— slowing down will win you more marks than new chapters." : "— fixing the roots will win you more than more practice."}</span>
        </p>
        <ul className="mt-3 space-y-1.5">
          {top.map((k) => (
            <li key={k.type} className="flex items-center gap-3 text-[13px]">
              <span className="w-40 shrink-0 truncate">{k.label}</span>
              <span className="h-2 flex-1 rounded-full bg-elev-2"><span className={cn("block h-2 rounded-full", k.careless ? "bg-warn" : "bg-bad")} style={{ width: `${(100 * k.count) / most}%` }} /></span>
              <span className="w-6 text-right tabular-nums text-muted">{k.count}</span>
            </li>
          ))}
        </ul>
      </div>
    </Card>
  );
}
