const BASE = "/api/v1";
let access = localStorage.getItem("tv_access");
let refresh = localStorage.getItem("tv_refresh");

/** The platform owner can open any company: the chosen company id is sent with every request (X-Company). */
export const getCompany = () => localStorage.getItem("tv_company") || "";
export function setCompany(id: string | number | null) { if (id) localStorage.setItem("tv_company", String(id)); else localStorage.removeItem("tv_company"); }
const companyHeader = (): Record<string, string> => { const c = getCompany(); return c ? { "X-Company": c } : {}; };

export const getToken = () => access;
export function setTokens(a: string, r?: string) {
  access = a; localStorage.setItem("tv_access", a);
  if (r) { refresh = r; localStorage.setItem("tv_refresh", r); }
}
export function clearTokens() {
  access = refresh = null; localStorage.removeItem("tv_access"); localStorage.removeItem("tv_refresh"); localStorage.removeItem("tv_company");
}

export class ApiError extends Error {
  status: number; data: any;
  constructor(status: number, data: any) {
    super(formatError(data) || `Request failed (${status})`); this.status = status; this.data = data;
  }
}

export function formatError(d: any): string {
  if (!d) return "";
  if (typeof d === "string") return d;
  if (Array.isArray(d)) return d.map(formatError).join(" ");
  if (d.detail) return formatError(d.detail);
  return Object.entries(d).map(([k, v]) => `${k}: ${formatError(v)}`).join(" · ");
}

async function raw(path: string, opts: any) {
  return fetch(BASE + path, {
    method: opts.method || "GET",
    headers: { "Content-Type": "application/json", ...(access ? { Authorization: `Bearer ${access}` } : {}), ...companyHeader() },
    body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
  });
}

export async function api(path: string, opts: { method?: string; body?: any } = {}): Promise<any> {
  let res = await raw(path, opts);
  if (res.status === 401 && refresh && !path.startsWith("/auth/")) {
    const r = await fetch(BASE + "/auth/refresh/", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ refresh }),
    });
    if (r.ok) { setTokens((await r.json()).access); res = await raw(path, opts); }
    else { clearTokens(); window.location.href = "/login"; }
  }
  const text = await res.text();
  let data: any = null;
  try { data = text ? JSON.parse(text) : null; }
  catch {   // the server (or the dev proxy) answered with a web page, not data: never show "Unexpected token '<'"
    const detail = res.status === 401 || res.status === 403 ? "You do not have access to this."
      : res.status === 404 ? "This information is not available (404). Ask your administrator."
      : res.status >= 500 ? "The server had a problem. Please try again; if it keeps happening tell your administrator."
      : "The server sent an answer the app could not read. Please try again.";
    throw new ApiError(res.ok ? 502 : res.status, { detail });
  }
  if (!res.ok) throw new ApiError(res.status, data);
  return data;
}

/** Follow pagination and return every row (for dropdowns / small reference lists). */
export async function fetchAll(path: string): Promise<any[]> {
  const out: any[] = [];
  let next: string | null = path;
  for (let i = 0; next && i < 40; i++) {
    const d: any = await api(next);
    if (Array.isArray(d)) return d;
    out.push(...d.results);
    next = d.next ? d.next.replace(/^https?:\/\/[^/]+\/api\/v1/, "") : null;
  }
  return out;
}

export async function login(username: string, password: string) {
  const d = await api("/auth/token/", { method: "POST", body: { username, password } });
  setTokens(d.access, d.refresh);
}

export const money = (v: any) =>
  Number(v ?? 0).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

/** Download a file from an authenticated endpoint (exports). */
export async function downloadFile(path: string, fallbackName: string) {
  let res = await fetch(BASE + path, { headers: { ...(access ? { Authorization: `Bearer ${access}` } : {}), ...companyHeader() } });
  if (res.status === 401 && refresh) {
    const r = await fetch(BASE + "/auth/refresh/", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ refresh }) });
    if (r.ok) { setTokens((await r.json()).access); res = await fetch(BASE + path, { headers: { Authorization: `Bearer ${access}`, ...companyHeader() } }); }
  }
  if (!res.ok) {
    let d: any = null; try { d = await res.json(); } catch { /* not json */ }
    throw new ApiError(res.status, d);
  }
  const m = /filename="([^"]+)"/.exec(res.headers.get("Content-Disposition") || "");
  const a = document.createElement("a");
  a.href = URL.createObjectURL(await res.blob());
  a.download = m ? m[1] : fallbackName; a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 10000);
}

/** Multipart upload (the browser sets the boundary itself, so no JSON content type). */
export async function upload(path: string, form: FormData): Promise<any> {
  const res = await fetch(BASE + path, { method: "POST", headers: { ...(access ? { Authorization: `Bearer ${access}` } : {}), ...companyHeader() }, body: form });
  const text = await res.text(); const data = text ? JSON.parse(text) : null;
  if (!res.ok) throw new ApiError(res.status, data);
  return data;
}
/** Authenticated download: files are never served from a public URL. */
export async function download(path: string, name: string) {
  const res = await fetch(BASE + path.replace(/^\/api\/v1/, ""), { headers: { ...(access ? { Authorization: `Bearer ${access}` } : {}), ...companyHeader() } });
  if (!res.ok) { let d: any = null; try { d = await res.json(); } catch { /* not json */ } throw new ApiError(res.status, d); }
  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement("a"); a.href = url; a.download = name; document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(url), 2000);
}
