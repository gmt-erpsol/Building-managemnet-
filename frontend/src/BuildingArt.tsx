import { STATUS_COLOR } from "./ui";
import { tr } from "./i18n";

/** Architectural elevation of a real building: one band per real floor, one window per real unit, lit by the unit's real status.
 *  Floors/units come from the application's records; nothing here is decorative data. */
export type ArtFloor = { id: number; level: number; units: { id: number; status: string }[] };

export default function BuildingArt({ floors, height = 150, selected, onFloor }: { floors: ArtFloor[]; height?: number; selected?: number | null; onFloor?: (id: number) => void }) {
  const fl = [...floors].sort((a, b) => b.level - a.level);                    // top floor first
  const n = Math.max(fl.length, 1);
  const W = 150, base = 14, roof = 16, fh = Math.max(9, Math.min(22, (height - base - roof) / n));
  const H = roof + n * fh + base;
  return (
    <svg viewBox={`0 0 ${W} ${H}`} style={{ height }} className="w-auto max-w-full" role="img" aria-label={tr("Building with {0} floors", fl.length)}>
      <rect x="8" y={H - base} width={W - 16} height={base - 6} rx="2" fill="var(--c-line)" />
      <polygon points={`${W / 2 - 30},${roof} ${W / 2 + 30},${roof} ${W / 2 + 26},${roof - 7} ${W / 2 - 26},${roof - 7}`} fill="var(--c-accent)" opacity=".9" />
      <line x1={W / 2} y1={roof - 7} x2={W / 2} y2={2} stroke="var(--c-accent)" strokeWidth="1.2" />
      {fl.map((f, i) => {
        const y = roof + i * fh, on = selected === f.id, cols = Math.max(1, f.units.length), ww = (W - 40) / Math.max(cols, 1);
        return (
          <g key={f.id} onClick={onFloor ? () => onFloor(f.id) : undefined} style={{ cursor: onFloor ? "pointer" : "default" }}>
            <rect x="20" y={y} width={W - 40} height={fh - 1} fill={on ? "color-mix(in srgb, var(--c-accent) 22%, var(--c-surface2))" : "var(--c-surface2)"} stroke="var(--c-line)" strokeWidth=".6" />
            {f.units.map((u, k) => {
              const w = Math.min(ww - 2, 16);
              return <rect key={u.id} x={20 + 2 + k * ww + (ww - 2 - w) / 2} y={y + 2} width={Math.max(3, w)} height={fh - 5} rx="1" fill={STATUS_COLOR[u.status] || "#8b9186"} opacity={u.status === "occupied" ? 0.95 : 0.55} />;
            })}
            {!f.units.length && <text x={W / 2} y={y + fh / 2 + 2} textAnchor="middle" fontSize="6" fill="var(--c-muted)">{tr("no units")}</text>}
            <title>{tr("Level {0}: {1}/{2} units occupied", f.level, f.units.filter((u) => u.status === "occupied").length, f.units.length)}</title>
          </g>);
      })}
    </svg>);
}
