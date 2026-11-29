import { Bar, CartesianGrid, ComposedChart, Line, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { Overview } from "@/lib/types";

/** The dashboard's "This week" chart: minutes studied (bars) and quiz accuracy (line). Its own file so the chart library
    (about 110 KB compressed) loads after the dashboard has drawn, not before. */
export default function WeekChart({ week }: { week: Overview["week"] }) {
  return (
    <ResponsiveContainer width="100%" height="100%">
      <ComposedChart data={week} margin={{ top: 10, right: 12, left: -12, bottom: 0 }}>
        <defs>
          <linearGradient id="bar" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="var(--accent)" stopOpacity={0.95} />
            <stop offset="100%" stopColor="var(--accent)" stopOpacity={0.35} />
          </linearGradient>
        </defs>
        <CartesianGrid vertical={false} stroke="var(--line)" />
        <XAxis dataKey="label" tickLine={false} axisLine={false} tick={{ fill: "var(--muted)", fontSize: 12 }} />
        <YAxis yAxisId="m" allowDecimals={false} tickLine={false} axisLine={false} tick={{ fill: "var(--muted)", fontSize: 12 }} />
        <YAxis yAxisId="a" orientation="right" domain={[0, 100]} hide />
        <Tooltip content={<ChartTooltip />} cursor={{ fill: "var(--elev-2)", radius: 8 }} />
        <Bar yAxisId="m" dataKey="minutes" name="Minutes" fill="url(#bar)" radius={[8, 8, 3, 3]} maxBarSize={38} />
        <Line yAxisId="a" dataKey="accuracy" name="Accuracy" stroke="var(--accent-2)" strokeWidth={2.5} dot={{ r: 3, fill: "var(--accent-2)" }} connectNulls />
      </ComposedChart>
    </ResponsiveContainer>
  );
}

function ChartTooltip({ active, payload, label }: { active?: boolean; payload?: { name: string; value: number; color: string }[]; label?: string }) {
  if (!active || !payload?.length) return null;
  return (
    <div className="rounded-xl border border-line-strong bg-elev px-3 py-2 text-xs shadow-xl">
      <div className="mb-1 font-medium">{label}</div>
      {payload.map((p) => (
        <div key={p.name} className="flex items-center gap-2 text-fg-soft">
          <span className="h-2 w-2 rounded-full" style={{ background: p.color }} />{p.name}: <b className="text-fg">{p.value ?? "—"}{p.name === "Accuracy" ? "%" : " min"}</b>
        </div>
      ))}
    </div>
  );
}
