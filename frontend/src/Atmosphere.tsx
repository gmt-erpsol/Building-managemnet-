import { useEffect, useRef } from "react";

/** Slow ambient gradient orbs + faint architectural grid + a few floating light points.
 *  Decorative only: pointer-events none, paused when the tab is hidden, static under prefers-reduced-motion. */
export default function Atmosphere({ particles = 36, subtle = false, grid = true }: { particles?: number; subtle?: boolean; grid?: boolean }) {
  const ref = useRef<HTMLCanvasElement>(null);
  const root = useRef<HTMLDivElement>(null);

  // gentle parallax: the light fields and the skyline move a few pixels against the pointer
  useEffect(() => {
    const el = root.current; if (!el || subtle || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    let raf = 0;
    const mv = (e: MouseEvent) => { cancelAnimationFrame(raf); raf = requestAnimationFrame(() => {
      el.style.setProperty("--mx", String((e.clientX / window.innerWidth - 0.5).toFixed(3))); el.style.setProperty("--my", String((e.clientY / window.innerHeight - 0.5).toFixed(3))); }); };
    window.addEventListener("mousemove", mv, { passive: true });
    return () => { window.removeEventListener("mousemove", mv); cancelAnimationFrame(raf); };
  }, [subtle]);

  useEffect(() => {
    document.body.classList.toggle("tab-hidden", document.hidden);
    const vis = () => document.body.classList.toggle("tab-hidden", document.hidden);
    document.addEventListener("visibilitychange", vis);
    return () => document.removeEventListener("visibilitychange", vis);
  }, []);

  useEffect(() => {
    const cv = ref.current; if (!cv || particles <= 0) return;
    const ctx = cv.getContext("2d"); if (!ctx) return;
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    let w = 0, h = 0, raf = 0, last = 0;
    const dpr = Math.min(window.devicePixelRatio || 1, 1.5);
    const pts = Array.from({ length: particles }, () => ({
      x: Math.random(), y: Math.random(), r: 0.6 + Math.random() * 1.8, a: 0.15 + Math.random() * 0.5,
      vx: (Math.random() - 0.5) * 0.00002, vy: -0.00001 - Math.random() * 0.00003, p: Math.random() * 6.28,
    }));
    const css = () => getComputedStyle(document.documentElement).getPropertyValue("--c-accent").trim() || "#c49a55";
    const resize = () => {
      const r = cv.getBoundingClientRect(); w = r.width; h = r.height;
      cv.width = Math.max(1, w * dpr); cv.height = Math.max(1, h * dpr); ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    };
    const draw = (t: number) => {
      const dt = Math.min(64, t - last); last = t;
      ctx.clearRect(0, 0, w, h);
      const col = css();
      for (const p of pts) {
        if (!reduce) { p.x += p.vx * dt; p.y += p.vy * dt; if (p.y < -0.02) { p.y = 1.02; p.x = Math.random(); } if (p.x < -0.02) p.x = 1.02; if (p.x > 1.02) p.x = -0.02; }
        const tw = reduce ? 1 : 0.65 + 0.35 * Math.sin(t / 1600 + p.p);
        ctx.globalAlpha = p.a * tw * (subtle ? 0.6 : 1); ctx.fillStyle = col;
        ctx.beginPath(); ctx.arc(p.x * w, p.y * h, p.r, 0, 6.2832); ctx.fill();
      }
      ctx.globalAlpha = 1;
    };
    const loop = (t: number) => { if (!document.hidden) draw(t); raf = requestAnimationFrame(loop); };
    resize(); draw(0);
    if (!reduce) raf = requestAnimationFrame(loop);
    const ro = new ResizeObserver(() => { resize(); draw(last); }); ro.observe(cv);
    return () => { cancelAnimationFrame(raf); ro.disconnect(); };
  }, [particles, subtle]);

  return (
    <div ref={root} className={`atmos ${subtle ? "atmos-sub" : ""}`} aria-hidden>
      <div className="layer far"><div className="orb o1" /><div className="orb o2" /><div className="orb o3" /><div className="orb o4" /></div>
      {grid && <div className="grid" />}
      {!subtle && <div className="layer near"><Skyline /></div>}
      {particles > 0 && <canvas ref={ref} />}
    </div>
  );
}

/** Faint architectural outlines: towers, a hotel block and a crane, drawn once with thin lines. Purely decorative. */
function Skyline() {
  const b: [number, number, number][] = [[40, 120, 70], [120, 200, 60], [190, 150, 80], [280, 260, 70], [360, 180, 90], [460, 230, 60], [530, 140, 80], [620, 300, 66], [700, 170, 74], [785, 210, 70], [870, 130, 90], [970, 250, 60], [1040, 160, 80], [1130, 220, 70]];
  return (
    <svg className="skyline" viewBox="0 0 1200 340" preserveAspectRatio="xMidYMax slice" fill="none" stroke="var(--c-accent)" strokeWidth="1">
      {b.map(([x, h, w], i) => (<g key={i} opacity={0.35 + (i % 3) * 0.15}>
        <rect x={x} y={340 - h} width={w} height={h} pathLength={1} className="sk" style={{ animationDelay: `${i * 90}ms` }} />
        {Array.from({ length: Math.floor(h / 28) }, (_, r) => <line key={r} x1={x} x2={x + w} y1={340 - h + 18 + r * 28} y2={340 - h + 18 + r * 28} opacity=".35" />)}
        {Array.from({ length: Math.floor(w / 22) }, (_, c) => <line key={c} x1={x + 11 + c * 22} x2={x + 11 + c * 22} y1={340 - h} y2={340} opacity=".18" />)}</g>))}
      <g opacity=".5"><path d="M1160 340V120M1130 120h70M1160 120l-40 40M1160 120l60 -30M1200 90v28" /></g>
    </svg>);
}
