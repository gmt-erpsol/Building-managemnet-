import { createContext, useContext, useState, ReactNode } from "react";

/** The building chosen in the header (company -> building -> floor -> unit). Dashboard and Stacking plan follow it; other pages show everything. */
const Ctx = createContext<{ buildingId: string; setBuildingId: (v: string) => void }>({ buildingId: "", setBuildingId: () => {} });
export const useScope = () => useContext(Ctx);
export function ScopeProvider({ children }: { children: ReactNode }) {
  const [buildingId, set] = useState(localStorage.getItem("tv_scope_building") || "");
  const setBuildingId = (v: string) => { set(v); if (v) localStorage.setItem("tv_scope_building", v); else localStorage.removeItem("tv_scope_building"); };
  return <Ctx.Provider value={{ buildingId, setBuildingId }}>{children}</Ctx.Provider>;
}
