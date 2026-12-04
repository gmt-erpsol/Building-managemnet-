import { useState } from "react";
import { tr } from "./i18n";

/** Dependency-free SVG charts that follow the theme tokens. All values come from the caller (real API data). */
const nf = (n: number) => Math.abs(n) >= 1e6 ? (n / 1e6).toFixed(1) + "M" : Math.abs(n) >= 1e3 ? (n / 1e3).toFixed(0) + "k" : String(Math.round(n));

export type Series = { name: string; color: string; values: number[] };

export function AreaChart({ labels, series, height = 210, format = (n: number) => n.toLocaleString("en-US", { maximumFractionDigits: 0 }) }:
  { labels: string[]; series: Series[]; height?: number; format?: (n: number) => string }) {
  const [hover, setHover] = useState<number | null>(null);
  const W = 640, H = height, pl = 40, pr = 10, pt = 12, pb = 24;
  const max = Math.max(1, ...series.flatMap((s) => s.values));
  const n = Math.max(1, labels.length - 1);
  const x = (i: number) => pl + (i / n) * (W - pl - pr);
  const y = (v: number) => pt + (1 - v / max) * (H - pt - pb);
  const path = (v: number[]) => v.map((a, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(a).toFixed(1)}`).join(" ");
  const ticks = [0, 0.25, 0.5, 0.75, 1];
  const none = series.every((s) => s.values.every((v) => !v));
  return (
    <div className="relative">
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-auto" role="img" aria-label={series.map((s) => s.name).join(" and ") + " by month"}
        onMouseLeave={() => setHover(null)}
        onMouseMove={(e) => { const r = (e.currentTarget as SVGSVGElement).getBoundingClientRect(); const px = ((e.clientX - r.left) / r.width) * W; setHover(Math.min(labels.length - 1, Math.max(0, Math.round(((px - pl) / (W - pl - pr)) * n)))); }}>
        <defs>{series.map((s, i) => <linearGradient key={i} id={`ag${i}`} x1="0" x2="0" y1="0" y2="1"><stop offset="0" stopColor={s.color} stopOpacity=".32" /><stop offset="1" stopColor={s.color} stopOpacity="0" /></linearGradient>)}</defs>
        {ticks.map((t) => <g key={t}><line x1={pl} x2={W - pr} y1={y(max * t)} y2={y(max * t)} stroke="var(--c-line)" strokeDasharray={t ? "3 4" : ""} />
          <text x={pl - 6} y={y(max * t) + 3} textAnchor="end" fontSize="10" fill="var(--c-muted)">{nf(max * t)}</text></g>)}
        {labels.map((l, i) => <text key={i} x={x(i)} y={H - 6} textAnchor="middle" fontSize="10" fill="var(--c-muted)">{tr(l)}</text>)}
        {series.map((s, i) => (<g key={s.name}>
          <path d={`${path(s.values)} L${x(s.values.length - 1)},${y(0)} L${x(0)},${y(0)} Z`} fill={`url(#ag${i})`} />
          <path d={path(s.values)} fill="none" stroke={s.color} strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" pathLength={1} className="draw" />
        </g>))}
        {hover !== null && <g><line x1={x(hover)} x2={x(hover)} y1={pt} y2={H - pb} stroke="var(--c-muted)" strokeDasharray="3 3" />
          {series.map((s) => <circle key={s.name} cx={x(hover)} cy={y(s.values[hover] || 0)} r="4" fill={s.color} stroke="var(--c-surface)" strokeWidth="2" />)}</g>}
      </svg>
      {none && <div className="absolute inset-0 grid place-items-center text-sm text-muted pointer-events-none">{tr("No postings yet this year")}</div>}
      {hover !== null && (
        <div className="absolute top-1 glass rounded-lg px-3 py-2 text-xs pointer-events-none card-shadow" style={{ left: `${Math.min(72, Math.max(2, (x(hover) / W) * 100 - 8))}%` }}>
          <div className="font-medium mb-1">{tr(labels[hover])}</div>
          {series.map((s) => <div key={s.name} className="flex items-center gap-2"><i className="w-2 h-2 rounded-sm" style={{ background: s.color }} />{tr(s.name)}<b className="num ml-auto pl-3">{format(s.values[hover] || 0)}</b></div>)}
        </div>)}
    </div>
  );
}

export function Donut({ slices, size = 150, center, sub }: { slices: { label: string; value: number; color: string }[]; size?: number; center?: string; sub?: string }) {
  const total = slices.reduce((a, s) => a + s.value, 0);
  const r = 52, c = 2 * Math.PI * r; let off = 0;
  return (
    <svg width={size} height={size} viewBox="0 0 140 140" role="img" aria-label={slices.map((s) => `${s.label} ${s.value}`).join(", ")}>
      <circle cx="70" cy="70" r={r} fill="none" stroke="var(--c-surface2)" strokeWidth="14" />
      {total > 0 && slices.filter((s) => s.value > 0).map((s) => {
        const len = (s.value / total) * c, el = (
          <circle key={s.label} cx="70" cy="70" r={r} fill="none" stroke={s.color} strokeWidth="14" strokeDasharray={`${Math.max(0, len - 2)} ${c}`} strokeDashoffset={-off} transform="rotate(-90 70 70)" style={{ transition: "stroke-dasharray .6s var(--ease)" }}><title>{`${s.label}: ${s.value}`}</title></circle>);
        off += len; return el; })}
      <text x="70" y="68" textAnchor="middle" fontSize="22" fontWeight="600" fill="var(--c-fg)">{tr(center)}</text>
      <text x="70" y="86" textAnchor="middle" fontSize="10" fill="var(--c-muted)">{tr(sub)}</text>
    </svg>
  );
}

export function Meter({ value, max = 100, tone = "var(--c-primary)", label, right }: { value: number; max?: number; tone?: string; label?: string; right?: string }) {
  const pct = Math.max(0, Math.min(100, max ? (value / max) * 100 : 0));
  return (<div>{(label || right) && <div className="flex justify-between text-xs mb-1.5"><span className="text-muted">{tr(label)}</span><span className="num font-medium">{tr(right)}</span></div>}
    <div className="h-2 rounded-full bg-surface2 overflow-hidden" role="progressbar" aria-valuenow={Math.round(pct)} aria-valuemin={0} aria-valuemax={100} aria-label={tr(label)}>
      <div className="h-full rounded-full" style={{ width: `${pct}%`, background: tone, transition: "width .8s var(--ease)" }} /></div></div>);
}

export function Ring({ value, size = 128, label, sub, tone = "var(--c-primary)" }: { value: number | null; size?: number; label?: string; sub?: string; tone?: string }) {
  const r = 50, c = 2 * Math.PI * r, v = value === null ? 0 : Math.max(0, Math.min(100, value));
  return (
    <svg width={size} height={size} viewBox="0 0 120 120" role="img" aria-label={`${label || "Value"}: ${value === null ? "no data" : value + "%"}`}>
      <defs><linearGradient id={`rg${label}`} x1="0" y1="0" x2="1" y2="1"><stop offset="0" stopColor="var(--c-cyan)" /><stop offset="1" stopColor={tone} /></linearGradient></defs>
      <circle cx="60" cy="60" r={r} fill="none" stroke="var(--c-surface2)" strokeWidth="10" />
      <circle cx="60" cy="60" r={r} fill="none" stroke={`url(#rg${label})`} strokeWidth="10" strokeLinecap="round" strokeDasharray={`${(v / 100) * c} ${c}`} transform="rotate(-90 60 60)" style={{ transition: "stroke-dasharray .9s var(--ease)" }} />
      <text x="60" y="62" textAnchor="middle" fontSize="22" fontWeight="650" fill="var(--c-fg)">{value === null ? "—" : `${value}%`}</text>
      <text x="60" y="80" textAnchor="middle" fontSize="9" fill="var(--c-muted)">{tr(sub)}</text>
    </svg>);
}

export function HBars({ rows, format = (n: number) => n.toLocaleString("en-US", { maximumFractionDigits: 0 }), color = "var(--c-primary)" }:
  { rows: { label: string; value: number; sub?: string }[]; format?: (n: number) => string; color?: string }) {
  const max = Math.max(1, ...rows.map((r) => Math.abs(r.value)));
  return (<ul className="space-y-3">{rows.map((r) => (
    <li key={r.label}><div className="flex justify-between text-sm mb-1"><span className="truncate pr-2">{tr(r.label)}{r.sub && <span className="text-muted text-xs"> · {tr(r.sub)}</span>}</span><b className="num">{format(r.value)}</b></div>
      <div className="h-2 rounded-full bg-surface2 overflow-hidden"><div className="h-full rounded-full" style={{ width: `${(Math.abs(r.value) / max) * 100}%`, background: r.value < 0 ? "var(--c-danger)" : color, transition: "width .8s var(--ease)" }} /></div></li>))}
    {!rows.length && <li className="text-sm text-muted">{tr("No data for this period.")}</li>}</ul>);
}

export function GroupedBars({ labels, series, height = 190, format = (n: number) => String(n) }: { labels: string[]; series: Series[]; height?: number; format?: (n: number) => string }) {
  const [hover, setHover] = useState<number | null>(null);
  const W = 640, H = height, pl = 40, pb = 24, pt = 10;
  const max = Math.max(1, ...series.flatMap((s) => s.values));
  const gw = (W - pl - 8) / Math.max(1, labels.length), bw = Math.min(26, (gw - 8) / series.length);
  return (
    <div className="relative">
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-auto" role="img" aria-label={series.map((s) => s.name).join(" and ")} onMouseLeave={() => setHover(null)}>
        {[0, .5, 1].map((t) => <g key={t}><line x1={pl} x2={W - 8} y1={pt + (1 - t) * (H - pt - pb)} y2={pt + (1 - t) * (H - pt - pb)} stroke="var(--c-line)" strokeDasharray={t ? "3 4" : ""} />
          <text x={pl - 6} y={pt + (1 - t) * (H - pt - pb) + 3} textAnchor="end" fontSize="10" fill="var(--c-muted)">{nf(max * t)}</text></g>)}
        {labels.map((l, i) => (<g key={i} onMouseEnter={() => setHover(i)}>
          <rect x={pl + i * gw} y={pt} width={gw} height={H - pt - pb} fill={hover === i ? "var(--c-primary)" : "transparent"} opacity=".06" />
          {series.map((s, k) => { const h = ((s.values[i] || 0) / max) * (H - pt - pb); return <rect key={k} x={pl + i * gw + (gw - bw * series.length) / 2 + k * bw} y={H - pb - h} width={bw - 2} height={h} rx="3" fill={s.color} className="bar-grow" style={{ animationDelay: `${i * 40}ms` }} />; })}
          <text x={pl + i * gw + gw / 2} y={H - 6} textAnchor="middle" fontSize="10" fill="var(--c-muted)">{l.slice(2)}</text></g>))}
      </svg>
      {hover !== null && <div className="absolute top-0 right-0 glass rounded-lg px-3 py-2 text-xs pointer-events-none"><div className="font-medium mb-1">{tr(labels[hover])}</div>
        {series.map((s) => <div key={s.name} className="flex items-center gap-2"><i className="w-2 h-2 rounded-sm" style={{ background: s.color }} />{tr(s.name)}<b className="num ml-auto pl-3">{format(s.values[hover] || 0)}</b></div>)}</div>}
    </div>);
}
