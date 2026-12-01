/** Ethiopian calendar (display only). Dates are always stored and typed as Gregorian ISO (YYYY-MM-DD). */
export const ET_MONTHS = ["Meskerem", "Tikimt", "Hidar", "Tahsas", "Tir", "Yekatit", "Megabit", "Miazia", "Ginbot", "Sene", "Hamle", "Nehase", "Pagume"];
const ET_EPOCH = 1724221; // JDN of 1 Meskerem, year 1

export function gregorianToJdn(y: number, m: number, d: number): number {
  const a = Math.floor((14 - m) / 12), yy = y + 4800 - a, mm = m + 12 * a - 3;
  return d + Math.floor((153 * mm + 2) / 5) + 365 * yy + Math.floor(yy / 4) - Math.floor(yy / 100) + Math.floor(yy / 400) - 32045;
}
export function jdnToGregorian(j: number): [number, number, number] {
  const a = j + 32044, b = Math.floor((4 * a + 3) / 146097), c = a - Math.floor((146097 * b) / 4);
  const d = Math.floor((4 * c + 3) / 1461), e = c - Math.floor((1461 * d) / 4), m = Math.floor((5 * e + 2) / 153);
  return [100 * b + d - 4800 + Math.floor(m / 10), m + 3 - 12 * Math.floor(m / 10), e - Math.floor((153 * m + 2) / 5) + 1];
}
const etStart = (y: number) => ET_EPOCH + 365 * (y - 1) + Math.floor(y / 4); // JDN of 1 Meskerem of year y
export function gregorianToEthiopian(y: number, m: number, d: number): [number, number, number] {
  const jdn = gregorianToJdn(y, m, d);
  let year = Math.floor((jdn - ET_EPOCH) / 365.25) + 1;
  while (etStart(year + 1) <= jdn) year++;
  while (etStart(year) > jdn) year--;
  const n = jdn - etStart(year);
  return [year, Math.floor(n / 30) + 1, (n % 30) + 1];
}
export function ethiopianToGregorian(y: number, m: number, d: number): [number, number, number] {
  return jdnToGregorian(ET_EPOCH - 1 + 365 * (y - 1) + Math.floor(y / 4) + 30 * (m - 1) + d);
}
export const isEthiopianLeap = (y: number) => y % 4 === 3;

export type CalMode = "gregorian" | "ethiopian" | "both";
export const getCalMode = (): CalMode => (localStorage.getItem("tv_calendar") as CalMode) || "gregorian";
export function setCalMode(m: CalMode) { localStorage.setItem("tv_calendar", m); }

export function etString(iso: string): string {
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
  const [ey, em, ed] = gregorianToEthiopian(y, m, d);
  return `${ed} ${ET_MONTHS[em - 1]} ${ey}`;
}
/** Format a stored ISO date/datetime for display according to the chosen calendar. */
export function fmtDate(iso?: string | null): string {
  if (!iso) return "";
  const s = String(iso).slice(0, 10);
  if (!/^\d{4}-\d{2}-\d{2}$/.test(s)) return String(iso);
  const mode = getCalMode();
  if (mode === "gregorian") return s;
  const et = etString(s);
  return mode === "ethiopian" ? et : `${s} (${et})`;
}
