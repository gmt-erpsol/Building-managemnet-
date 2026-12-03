import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import "@fontsource/noto-sans-ethiopic";
import "./index.css";
import App from "./App";
import { AuthProvider } from "./auth";
import { ScopeProvider } from "./scope";

createRoot(document.getElementById("root")!).render(
  <StrictMode><BrowserRouter><AuthProvider><ScopeProvider><App /></ScopeProvider></AuthProvider></BrowserRouter></StrictMode>
);

// installable app (add to home screen); production builds only, so the dev server is never cached
if ("serviceWorker" in navigator && import.meta.env.PROD) {
  window.addEventListener("load", () => { navigator.serviceWorker.register("/sw.js").catch(() => { /* optional */ }); });
}
