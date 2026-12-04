import { isoLocal } from "./ui";
import { fmtDate } from "./calendar";
import { tr } from "./i18n";

const DAY = 86400000;
const ms = (d: string) => new Date(d + "T00:00:00").getTime();

/** Gantt chart of a project's work packages and milestones. Pure HTML/CSS; dates and percentages come from the API. */
export default function Gantt({ packages, milestones, start, end }: { packages: any[]; milestones: any[]; start?: string | null; end?: string | null }) {
  const dates = [start, end, ...packages.flatMap((p) => [p.start, p.end]), ...milestones.map((m) => m.due)].filter(Boolean) as string[];
  if (!dates.length) return <p className="text-sm text-muted py-6 text-center">{tr("Add work packages and milestones to see the timeline.")}</p>;
  const todayIso = isoLocal(new Date());
  const all = [...dates, todayIso].map(ms);
  const t0 = Math.min(...all) - 3 * DAY, t1 = Math.max(...all) + 3 * DAY, span = t1 - t0;
  const pos = (d: string) => ((ms(d) - t0) / span) * 100;
  const months: { label: string; left: number }[] = [];
  const c = new Date(t0); c.setDate(1); c.setHours(0, 0, 0, 0);
  while (c.getTime() < t1) { months.push({ label: c.toLocaleDateString("en-GB", { month: "short", year: "2-digit" }), left: ((c.getTime() - t0) / span) * 100 }); c.setMonth(c.getMonth() + 1); }
  const showToday = ms(todayIso) >= t0 && ms(todayIso) <= t1;
  return (
    <div className="overflow-x-auto">
      <div className="min-w-[640px]">
        <div className="relative h-6 ml-44 border-b border-line text-[10px] text-muted">{months.filter((m) => m.left >= 0).map((m) => <span key={m.label + m.left} className="absolute top-1" style={{ left: `${m.left}%` }}>{tr(m.label)}</span>)}</div>
        <div className="relative">
          <div className="absolute inset-y-0 left-44 right-0 pointer-events-none">
            {months.filter((m) => m.left > 0).map((m) => <i key={m.left} className="absolute top-0 bottom-0 border-l border-line/60" style={{ left: `${m.left}%` }} />)}
            {showToday && <i className="absolute top-0 bottom-0 border-l-2 border-accent" style={{ left: `${pos(todayIso)}%` }}><b className="absolute -top-0.5 -translate-x-1/2 text-[9px] bg-accent text-white rounded px-1">today</b></i>}
          </div>
          {packages.map((p) => (
            <div key={p.id} className="flex items-center h-9 border-b border-line/50">
              <div className="w-44 shrink-0 pr-3 truncate text-sm" title={tr(p.name)}>{tr(p.name)}<div className="text-[10px] text-muted truncate">{p.contractor || "—"}</div></div>
              <div className="relative flex-1 h-full">
                <div className="absolute top-2 h-5 rounded-md overflow-hidden border" style={{ left: `${pos(p.start)}%`, width: `${Math.max(1.2, pos(p.end) - pos(p.start))}%`, borderColor: p.late ? "var(--c-danger)" : "var(--c-primary)", background: "color-mix(in srgb, var(--c-primary) 18%, transparent)" }}
                  title={`${p.name}: ${fmtDate(p.start)} → ${fmtDate(p.end)} · ${p.percent}%`}>
                  <div className="h-full" style={{ width: `${p.percent}%`, background: p.late ? "var(--c-danger)" : "linear-gradient(90deg, var(--c-primary), var(--c-cyan))", transition: "width .8s var(--ease)" }} />
                  <span className="absolute inset-0 px-1.5 text-[10px] leading-5 text-white mix-blend-normal font-medium">{tr(p.percent)}%</span></div></div></div>))}
          {milestones.length > 0 && <div className="flex items-center h-10 border-b border-line/50"><div className="w-44 shrink-0 pr-3 text-sm text-muted">{tr("Milestones")}</div>
            <div className="relative flex-1 h-full">{milestones.map((m) => (
              <div key={m.id} className="absolute top-2.5 -translate-x-1/2" style={{ left: `${pos(m.due)}%` }} title={`${m.name} · ${fmtDate(m.due)}${m.achieved_on ? " · achieved" : m.late ? " · overdue" : ""}`}>
                <span className="block w-4 h-4 rotate-45 rounded-[3px] border-2" style={{ background: m.achieved_on ? "var(--c-success)" : "var(--c-surface)", borderColor: m.achieved_on ? "var(--c-success)" : m.late ? "var(--c-danger)" : "var(--c-accent)" }} /></div>))}</div></div>}
        </div>
      </div>
    </div>);
}
