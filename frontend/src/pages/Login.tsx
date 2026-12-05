import { FormEvent, useEffect, useState } from "react";
import { Eye, EyeOff, Loader2, Languages, Building2, HardHat, BedDouble, Landmark } from "lucide-react";
import { useApp } from "../auth";
import { LANGS, tr } from "../i18n";
import Atmosphere from "../Atmosphere";
import CityScene from "../CityScene";
import { Logo, ThemeSwitch } from "../Layout";
import { FooterBar, ToastHost } from "../ui";

const REMEMBER = "tv_remember_user";

export default function Login() {
  const { login, t, lang, setLang, theme, setTheme } = useApp();
  const saved = localStorage.getItem(REMEMBER) || "";
  const [u, setU] = useState(saved); const [p, setP] = useState(""); const [remember, setRemember] = useState(!!saved);
  const [show, setShow] = useState(false); const [forgot, setForgot] = useState(false); const [err, setErr] = useState(""); const [busy, setBusy] = useState(false);
  // A printed QR code opens  /login#u=USERNAME&p=PASSWORD : the part after # never travels to the server. Fill the form, signs in, then wipe it from the address bar.
  useEffect(() => {
    const h = new URLSearchParams(window.location.hash.replace(/^#/, "")); const hu = h.get("u"), hp = h.get("p");
    if (!hu || !hp) return;
    window.history.replaceState(null, "", window.location.pathname);
    setU(hu); setP(hp); setBusy(true); setErr("");
    login(hu.trim(), hp).catch(() => setErr(t("auth.failed"))).finally(() => setBusy(false));
  }, []);  // eslint-disable-line
  const submit = async (e: FormEvent) => {
    e.preventDefault(); setBusy(true); setErr("");
    try { await login(u.trim(), p); if (remember) localStorage.setItem(REMEMBER, u.trim()); else localStorage.removeItem(REMEMBER); }
    catch { setErr(t("auth.failed")); } finally { setBusy(false); }
  };
  const pillars: [any, string][] = [[Building2, "Property"], [Landmark, "Finance"], [HardHat, "Construction"], [BedDouble, "Hospitality"]];
  const inp = "w-full rounded-xl bg-surface2/70 border border-line px-3.5 py-3 text-sm outline-none transition duration-150 hover:border-muted/40 focus:border-primary focus:ring-4 focus:ring-primary/20";
  return (
    <div className="relative min-h-full overflow-hidden bg-bg">
      <div className="scene" aria-hidden><CityScene /><div className="veil" /></div>
      <Atmosphere particles={44} grid={false} />
      <div className="relative z-10 min-h-full grid lg:grid-cols-[1.15fr_1fr]">
        <section className="hidden lg:flex flex-col justify-between p-12 xl:p-16">
          <Logo />
          <div className="fade-in">
            <div className="text-xs uppercase tracking-[.3em] text-accent mb-4">{tr("Property & Hospitality ERP")}</div>
            <h2 className="display text-5xl xl:text-6xl font-semibold leading-[1.05] tracking-tight max-w-xl text-gradient">{tr("One platform.")}<br />{tr("Every property.")}<br />{tr("Every operation.")}</h2>
            <p className="mt-6 text-muted max-w-md text-[15px]">{tr("Lease, bill, build and host on one ledger that always balances — for malls, hotels and developments.")}</p>
            <div className="mt-10 flex flex-wrap gap-3">{pillars.map(([I, l]) => (
              <span key={l} className="glass rounded-full pl-2.5 pr-3.5 py-1.5 text-sm flex items-center gap-2"><I size={15} className="text-accent" />{tr(l)}</span>))}</div>
          </div>
          <div className="text-2xl font-light tracking-wide text-fg/90">{tr("Smart Management.")}{" "}<b className="font-semibold text-accent">{tr("Greater Possibilities.")}</b></div>
        </section>
        <section className="flex items-center justify-center p-5 sm:p-8">
          <form onSubmit={submit} className="w-full max-w-md login-panel rounded-3xl p-7 sm:p-9 fade-in space-y-5" aria-labelledby="login-title">
            <div className="flex items-center justify-between gap-3">
              <div className="lg:hidden"><Logo /></div>
              <div className="ml-auto flex items-center gap-2">
                <label className="flex items-center gap-1.5 text-sm bg-surface2/70 border border-line rounded-lg px-2 py-1.5"><Languages size={15} className="text-muted" />
                  <select aria-label={t("common.language")} value={lang} onChange={(e) => setLang(e.target.value)} className="bg-transparent outline-none cursor-pointer">
                    {LANGS.map((l) => <option key={l.code} value={l.code} className="text-black">{tr(l.label)}</option>)}</select></label>
                <ThemeSwitch theme={theme} setTheme={setTheme} t={t} />
              </div>
            </div>
            <div><h1 id="login-title" className="text-2xl font-semibold">{t("auth.title")}</h1><p className="text-sm text-muted mt-1">{tr("TRIPLE VOX · Property & Hospitality ERP")}</p></div>
            <label className="block text-sm"><span className="text-muted">{t("auth.username")}</span>
              <input className={inp + " mt-1.5"} value={u} onChange={(e) => setU(e.target.value)} autoFocus={!saved} autoComplete="username" required /></label>
            <label className="block text-sm"><span className="text-muted">{t("auth.password")}</span>
              <div className="relative mt-1.5"><input className={inp + " pr-11"} type={show ? "text" : "password"} value={p} onChange={(e) => setP(e.target.value)} autoComplete="current-password" autoFocus={!!saved} required />
                <button type="button" onClick={() => setShow(!show)} aria-label={show ? tr("Hide password") : tr("Show password")} aria-pressed={show}
                  className="absolute right-2 top-1/2 -translate-y-1/2 p-1.5 rounded-lg text-muted hover:text-fg">{show ? <EyeOff size={17} /> : <Eye size={17} />}</button></div></label>
            <label className="flex items-center gap-2 text-sm text-muted cursor-pointer select-none"><input type="checkbox" checked={remember} onChange={(e) => setRemember(e.target.checked)} className="accent-[var(--c-primary)] w-4 h-4" />{tr("Remember my username on this device")}</label>
            <div className="flex justify-end -mt-2"><button type="button" onClick={() => setForgot(!forgot)} className="text-xs text-accent hover:underline">{tr("Forgot password?")}</button></div>
            {forgot && <div role="note" className="fade-in rounded-xl bg-primary/10 border border-primary/30 text-sm px-3.5 py-2.5">{tr("Passwords are reset by your company administrator (System Administration → Users → Reset password). Please contact them.")}</div>}
            {err && <div role="alert" className="fade-in rounded-xl bg-danger/10 text-danger text-sm px-3.5 py-2.5 border border-danger/30">{tr(err)}</div>}
            <button disabled={busy} className="w-full btn-primary text-primary-fg rounded-xl py-3 font-medium transition active:scale-[.98] hover:brightness-110 disabled:opacity-70 flex items-center justify-center gap-2">
              {busy ? <><Loader2 size={17} className="animate-spin" />{t("common.loading")}</> : t("auth.signin")}</button>
            <p className="text-center text-xs text-muted lg:hidden">{tr("One platform. Every property. Every operation.")}</p>
          </form>
        </section>
      </div>
      <div className="relative z-10"><FooterBar s={{}} /></div>
      <ToastHost />
    </div>
  );
}
