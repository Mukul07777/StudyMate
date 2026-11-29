import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, Printer } from "lucide-react";
import { Link, useParams } from "react-router-dom";
import { Logo } from "@/components/common";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/primitives";
import { api, ApiError } from "@/lib/api";

const LEVEL = { needs_support: "Needs support", on_track: "On track", advanced: "Advanced" } as const;

/** The Bridge Report: one printable page a college or coaching centre can file (NAAC 2.2.1, first-year bridge
    courses), built from what the class did on StudyMate. Outside the app shell so it prints as a clean document. */
export default function ClassReport() {
  const { id = "" } = useParams();
  const { data: r, isLoading, error } = useQuery({ queryKey: ["class-report", id], queryFn: () => api.classReport(Number(id)), retry: false });
  const on = new Date().toLocaleDateString("en-IN", { day: "numeric", month: "long", year: "numeric" });
  const pct = (v: number | null) => (v === null ? "–" : `${v}%`);

  return (
    <div className="report mx-auto max-w-4xl px-5 py-8 text-fg sm:px-8">
      <div className="no-print mb-6 flex flex-wrap items-center justify-between gap-3">
        <Link to={`/app/classes/${id}`} className="inline-flex min-h-10 items-center gap-1.5 text-sm text-muted hover:text-fg"><ArrowLeft className="h-4 w-4" /> Back to the class</Link>
        {r && <Button variant="primary" onClick={() => window.print()} icon={<Printer className="h-4 w-4" />}>Print or save as PDF</Button>}
      </div>
      {isLoading ? <div className="space-y-4"><Skeleton className="h-24" /><Skeleton className="h-64" /></div> : error || !r ? (
        <p className="text-sm text-muted">{error instanceof ApiError && error.status !== 404 ? error.message : "This report is only for the class's own teacher."}</p>
      ) : (
        <article className="space-y-8">
          <header className="border-b-2 border-fg pb-5">
            <div className="flex items-center justify-between gap-4"><Logo /><span className="text-xs text-muted">Generated {on}</span></div>
            <h1 className="mt-5 text-[30px] font-semibold leading-tight [overflow-wrap:anywhere]">Bridge Report: {r.class.name}</h1>
            <p className="mt-1 text-sm text-muted">Identifying and supporting students who need it, from their own diagnosed work. Last {r.window_days} days,
              {" "}{r.students_total} student{r.students_total === 1 ? "" : "s"}. For NAAC 2.2.1 (catering to student diversity) and first-year bridge courses.</p>
          </header>

          <Section n={1} title="How learners were identified">
            <ul className="list-disc space-y-1 pl-5 text-sm">{r.method.map((m) => <li key={m}>{m}</li>)}</ul>
          </Section>

          <Section n={2} title="Learner levels">
            <div className="grid grid-cols-3 border border-line">
              {(["needs_support", "on_track", "advanced"] as const).map((k) => (
                <div key={k} className="border-r border-line p-4 last:border-r-0">
                  <div className="text-[28px] font-semibold tabular-nums">{r.levels[k]}</div>
                  <div className="text-sm font-medium">{LEVEL[k]}</div>
                  <div className="mt-1 text-xs leading-relaxed text-muted">{r.criteria[k]}</div>
                </div>
              ))}
            </div>
          </Section>

          <Section n={3} title="Support delivered">
            <p className="text-sm">{r.programme.traces} root-cause trace{r.programme.traces === 1 ? "" : "s"} by {r.programme.students_traced} student{r.programme.students_traced === 1 ? "" : "s"};
              {" "}{r.programme.with_root} found a missing earlier-class idea; {r.programme.lessons} five-minute lesson{r.programme.lessons === 1 ? "" : "s"} taken;
              {" "}{r.programme.fixed} gap{r.programme.fixed === 1 ? "" : "s"} fixed and re-checked{r.programme.median_minutes_to_fix !== null ? ` (median ${r.programme.median_minutes_to_fix} minutes to fix)` : ""}.</p>
          </Section>

          <Section n={4} title="Outcome">
            {r.outcomes.retest_pairs ? (
              <p className="text-sm">On the topic each student was stuck on, re-tested with fresh questions: <b>{pct(r.outcomes.before)}</b> right before the fix,
                {" "}<b>{pct(r.outcomes.after)}</b> after ({r.outcomes.retest_pairs} student{r.outcomes.retest_pairs === 1 ? "" : "s"} with both).</p>
            ) : <p className="text-sm text-muted">No before-and-after re-tests yet: they appear once students finish a root-cause fix.</p>}
          </Section>

          <Section n={5} title="Where the class's gaps start">
            {r.roots.roots.length ? (
              <ul className="space-y-1 text-sm">{r.roots.roots.map((g) => (
                <li key={g.chapter_id}><b>{g.idea}</b> <span className="text-muted">({g.cls ? `Class ${g.cls} · ` : ""}{g.name})</span>: {g.students} student{g.students === 1 ? "" : "s"}, {g.fixed} fixed</li>
              ))}</ul>
            ) : <p className="text-sm text-muted">No root gaps traced yet.</p>}
          </Section>

          <Section n={6} title="Careless or conceptual">
            {r.mistakes.slips + r.mistakes.gaps ? (
              <p className="text-sm">From {r.mistakes.checked} checked solutions: <b>{r.mistakes.slips}</b> careless slips (accuracy drills) and <b>{r.mistakes.gaps}</b> gaps in an idea (re-teaching).
                {r.mistakes.chapters[0] && <> Most affected: {r.mistakes.chapters.slice(0, 3).map((c) => c.chapter).join(", ")}.</>}</p>
            ) : <p className="text-sm text-muted">No checked working yet.</p>}
          </Section>

          <Section n={7} title="Students">
            <div className="overflow-x-auto">
              <table className="w-full min-w-[640px] border-collapse text-left text-[13px]">
                <thead><tr className="border-b border-fg">
                  {["Student", "Level", "Open weak chapters", "Open root gaps", "Gaps fixed", "Slips / gaps (30 d)", "Syllabus"].map((h) => <th key={h} scope="col" className="py-2 pr-3 font-semibold">{h}</th>)}
                </tr></thead>
                <tbody>{r.students.map((s, i) => (
                  <tr key={`${i}-${s.name}`} className="border-b border-line align-top">
                    <th scope="row" className="py-2 pr-3 font-medium">{s.name}</th>
                    <td className="py-2 pr-3">{LEVEL[s.level]}</td>
                    <td className="py-2 pr-3">{s.weak_count}{s.weak.length ? <span className="block text-xs text-muted">{s.weak.join(", ")}</span> : null}</td>
                    <td className="py-2 pr-3 tabular-nums">{s.open_roots}</td>
                    <td className="py-2 pr-3 tabular-nums">{s.roots_fixed}</td>
                    <td className="py-2 pr-3 tabular-nums">{s.slips} / {s.gaps}</td>
                    <td className="py-2 pr-3 tabular-nums">{pct(s.syllabus_percent)}</td>
                  </tr>
                ))}</tbody>
              </table>
            </div>
          </Section>

          <footer className="border-t border-line pt-4 text-xs leading-relaxed text-muted">
            Every figure is counted from records in StudyMate, never estimated. Students shared this with their teacher by joining the class;
            it never includes their notes, doubts or answers. Faculty actions taken on this report can be noted here: ______________________
          </footer>
        </article>
      )}
    </div>
  );
}

function Section({ n, title, children }: { n: number; title: string; children: React.ReactNode }) {
  return (
    <section className="break-inside-avoid">
      <h2 className="mb-2 text-[15px] font-semibold uppercase tracking-[0.08em]">{n}. {title}</h2>
      {children}
    </section>
  );
}
