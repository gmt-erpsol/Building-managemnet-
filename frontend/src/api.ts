const BASE = "/api/v1";
/** Each browser tab keeps its own sign-in (sessionStorage), so different people can be signed in at the same time in different tabs and windows.
 *  A brand-new tab starts from the most recent sign-in (kept in localStorage) so people are not asked to sign in again; after that the tab is independent. */
const ss: Storage = (() => { try { sessionStorage.setItem("_t", "1"); sessionStorage.removeItem("_t"); return sessionStorage; } catch { return localStorage; } })();
const SEED = "tv_seed_";
const KEYS = ["tv_access", "tv_refresh", "tv_company", "tv_imp_back"];
if (ss !== localStorage && !ss.getItem("tv_refresh")) {
  for (const k of KEYS) { const v = localStorage.getItem(SEED + k) ?? localStorage.getItem(k); if (v) ss.setItem(k, v); }
}
const st = {
  get: (k: string) => ss.getItem(k),
  set: (k: string, v: string) => { ss.setItem(k, v); if (ss !== localStorage) { localStorage.setItem(SEED + k, v); localStorage.removeItem(k); } },
  del: (k: string) => { ss.removeItem(k); if (ss !== localStorage) { localStorage.removeItem(SEED + k); localStorage.removeItem(k); } },
};
let access = st.get("tv_access");
let refresh = st.get("tv_refresh");

/** The platform owner can open any company: the chosen company id is sent with every request (X-Company). */
export const getCompany = () => st.get("tv_company") || "";
export function setCompany(id: string | number | null) { if (id) st.set("tv_company", String(id)); else st.del("tv_company"); }
const companyHeader = (): Record<string, string> => { const c = getCompany(); return c ? { "X-Company": c } : {}; };

export const getToken = () => access;
export function setTokens(a: string, r?: string) {
  access = a; st.set("tv_access", a);
  if (r) { refresh = r; st.set("tv_refresh", r); }
}
export function clearTokens() {
  access = refresh = null; st.del("tv_access"); st.del("tv_refresh"); st.del("tv_company"); st.del(BACK);
}

/** Impersonation: the real person's own tokens are kept aside and put back when they return. */
const BACK = "tv_imp_back";
export const isImpersonating = () => !!st.get(BACK);
export function startImpersonation(a: string, r: string) {
  if (!st.get(BACK)) st.set(BACK, JSON.stringify({ access, refresh, company: getCompany() }));
  access = a; refresh = r; st.set("tv_access", a); st.set("tv_refresh", r); st.del("tv_company");
}
export async function stopImpersonation(skipServer = false) {
  if (!skipServer) try { await api("/impersonate/stop/", { method: "POST" }); } catch { /* the session may already have ended: still go back */ }
  let b: any = null; try { b = JSON.parse(st.get(BACK) || "null"); } catch { /* damaged */ }
  st.del(BACK);
  if (b?.access) { access = b.access; refresh = b.refresh; st.set("tv_access", b.access); if (b.refresh) st.set("tv_refresh", b.refresh); setCompany(b.company || null); }
  else clearTokens();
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
  // A payment form may name one of the company's bank accounts (`bank_account`). It travels as a header, so no screen's request body changes.
  let body = opts.body; let bank: string | undefined;
  if (body && typeof body === "object" && !Array.isArray(body) && "bank_account" in body) { const { bank_account, ...rest } = body; body = rest; if (bank_account) bank = String(bank_account); }
  return fetch(BASE + path, {
    method: opts.method || "GET",
    headers: { "Content-Type": "application/json", ...(access ? { Authorization: `Bearer ${access}` } : {}), ...companyHeader(), ...(bank ? { "X-Bank-Account": bank } : {}) },
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
}

export async function api(path: string, opts: { method?: string; body?: any } = {}): Promise<any> {
  let res = await raw(path, opts);
  if (res.status === 401 && refresh && !path.startsWith("/auth/")) {
    const r = await fetch(BASE + "/auth/refresh/", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ refresh }),
    });
    if (r.ok) { setTokens((await r.json()).access); res = await raw(path, opts); }
    else if (isImpersonating()) { await stopImpersonation(true); window.location.href = "/"; }     // the impersonation ended: back to the real person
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
/** Load a whole list. Asks for big pages (200 rows) and fetches the remaining pages in parallel, so a long list is one or two round trips, not one per 50 rows. */
export async function fetchAll(path: string): Promise<any[]> {
  const sep = path.includes("?") ? "&" : "?";
  const first: any = await api(/[?&]page_size=/.test(path) ? path : `${path}${sep}page_size=200`);
  if (Array.isArray(first)) return first;
  const out: any[] = [...first.results];
  if (!first.next || !first.results.length) return out;
  const size = first.results.length;
  const pages = Math.min(Math.ceil((first.count || 0) / size), 60);
  const base = /[?&]page_size=/.test(path) ? path : `${path}${sep}page_size=200`;
  const rest = await Promise.all(Array.from({ length: Math.max(0, pages - 1) }, (_, i) => api(`${base}&page=${i + 2}`)));
  for (const d of rest) out.push(...(d.results || []));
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
