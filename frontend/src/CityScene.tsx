/** Cinematic architectural scene for the login screen: glass towers with lit windows, a mall with a glowing canopy, reflections on a wet road
 *  and light streaks. Pure SVG (a handful of paths, no images), drawn deterministically so it never changes between visits.
 *  Decorative only: aria-hidden, only transform/opacity are animated, static under prefers-reduced-motion. */
const rng = (seed: number) => () => ((seed = (seed * 1664525 + 1013904223) >>> 0) / 4294967296);

type Tower = { x: number; w: number; h: number; tone: number; crown?: boolean };
const TOWERS: Tower[] = [
  { x: 20, w: 90, h: 250, tone: 0 }, { x: 118, w: 70, h: 340, tone: 1, crown: true }, { x: 196, w: 100, h: 210, tone: 0 },
  { x: 306, w: 84, h: 400, tone: 1, crown: true }, { x: 398, w: 110, h: 300, tone: 2 }, { x: 540, w: 150, h: 120, tone: 3 },
  { x: 710, w: 96, h: 370, tone: 1, crown: true }, { x: 814, w: 80, h: 250, tone: 0 }, { x: 902, w: 120, h: 320, tone: 2 }, { x: 1032, w: 84, h: 220, tone: 0 }, { x: 1124, w: 70, h: 280, tone: 1 },
];
const FILL = ["url(#tw0)", "url(#tw1)", "url(#tw2)", "url(#tw3)"];

function windows(t: Tower, base: number, seed: number) {
  const r = rng(seed), warm: string[] = [], cool: string[] = [];
  const cw = 9, ch = 12, gx = 5, gy = 7;
  for (let y = base - t.h + 16; y < base - 14; y += ch + gy) {
    for (let x = t.x + 8; x < t.x + t.w - cw - 4; x += cw + gx) {
      const p = r();
      if (p < 0.34) continue;
      (p < 0.62 ? warm : cool).push(`M${x} ${y}h${cw}v${ch}h-${cw}z`);
    }
  }
  return { warm: warm.join(""), cool: cool.join("") };
}

export default function CityScene() {
  const W = 1200, H = 620, base = 520;
  return (
    <svg className="city" viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="xMidYMax slice" aria-hidden focusable="false">
      <defs>
        <linearGradient id="tw0" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stopColor="#17403f" /><stop offset="1" stopColor="#0c2423" /></linearGradient>
        <linearGradient id="tw1" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stopColor="#1f5655" /><stop offset="1" stopColor="#102c2b" /></linearGradient>
        <linearGradient id="tw2" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stopColor="#2f5a62" /><stop offset="1" stopColor="#112a2a" /></linearGradient>
        <linearGradient id="tw3" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#247c72" /><stop offset="1" stopColor="#102d2c" /></linearGradient>
        <linearGradient id="road" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#0f2423" /><stop offset="1" stopColor="#091716" /></linearGradient>
        <linearGradient id="refl" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#d9b56f" stopOpacity=".34" /><stop offset="1" stopColor="#d9b56f" stopOpacity="0" /></linearGradient>
        <radialGradient id="moon" cx=".5" cy=".5" r=".5"><stop offset="0" stopColor="#f1e2bf" stopOpacity=".95" /><stop offset=".35" stopColor="#d9b56f" stopOpacity=".28" /><stop offset="1" stopColor="#d9b56f" stopOpacity="0" /></radialGradient>
        <filter id="blur6"><feGaussianBlur stdDeviation="6" /></filter>
      </defs>
      <circle cx="930" cy="120" r="170" fill="url(#moon)" />
      {/* towers */}
      {TOWERS.map((t, i) => {
        const w = windows(t, base, 91 + i * 17);
        return (<g key={i}>
          <rect x={t.x} y={base - t.h} width={t.w} height={t.h} fill={FILL[t.tone]} />
          <rect x={t.x} y={base - t.h} width={3} height={t.h} fill="#d9b56f" opacity=".35" />
          <path d={w.cool} fill="#cfe6e2" opacity=".55" className="win-b" style={{ animationDelay: `${(i % 5) * 1.3}s` }} />
          <path d={w.warm} fill="#ffd89a" opacity=".78" className="win-a" style={{ animationDelay: `${(i % 4) * 1.7}s` }} />
          {t.crown && <><rect x={t.x + t.w / 2 - 2} y={base - t.h - 36} width={4} height={36} fill="#d9b56f" opacity=".7" /><circle cx={t.x + t.w / 2} cy={base - t.h - 38} r={4} fill="#d9a35a" className="beacon" /></>}
          <rect x={t.x} y={base - 6} width={t.w} height={8} fill="#d9b56f" opacity=".18" />
        </g>);
      })}
      {/* mall canopy */}
      <g><path d="M520 400h190l20 22H500z" fill="#c49a55" opacity=".9" /><path d="M500 422h230" stroke="#f1e2bf" strokeWidth="2" opacity=".9" />
        <rect x="540" y="430" width="150" height="90" fill="#0c2423" opacity=".6" /></g>
      {/* palms / street lamps */}
      {[60, 470, 700, 1010].map((x, i) => (<g key={i}><rect x={x} y={base - 70} width="3" height="70" fill="#d9b56f" opacity=".6" /><circle cx={x + 1.5} cy={base - 74} r="5" fill="#ffe3a8" /><circle cx={x + 1.5} cy={base - 74} r="22" fill="#ffd89a" opacity=".18" filter="url(#blur6)" /></g>))}
      {/* road + reflection */}
      <rect x="0" y={base} width={W} height={H - base} fill="url(#road)" />
      <g transform={`translate(0 ${base * 2}) scale(1 -1)`} opacity=".5">{TOWERS.map((t, i) => <rect key={i} x={t.x} y={base - t.h * 0.38} width={t.w} height={t.h * 0.38} fill="url(#refl)" />)}</g>
      <g className="streaks" fill="none" strokeLinecap="round" strokeWidth="2">
        <path d={`M-100 ${base + 44}C300 ${base + 30} 700 ${base + 60} 1300 ${base + 36}`} stroke="#d9b56f" opacity=".55" className="streak s1" />
        <path d={`M-100 ${base + 66}C300 ${base + 82} 800 ${base + 52} 1300 ${base + 70}`} stroke="#c9763f" opacity=".4" className="streak s2" />
        <path d={`M-100 ${base + 88}C400 ${base + 70} 800 ${base + 100} 1300 ${base + 84}`} stroke="#ffe3a8" opacity=".35" className="streak s3" />
      </g>
    </svg>);
}
