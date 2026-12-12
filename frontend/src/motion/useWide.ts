import { useEffect, useState } from "react";

/** True on screens at least 1024 px wide (where evidence threads have room to draw). */
export function useWide(): boolean {
  const [wide, setWide] = useState(
    () =>
      typeof window !== "undefined" && Boolean(window.matchMedia?.("(min-width: 1024px)").matches),
  );
  useEffect(() => {
    const q = window.matchMedia?.("(min-width: 1024px)");
    if (!q) return;
    const on = () => setWide(q.matches);
    q.addEventListener("change", on);
    return () => q.removeEventListener("change", on);
  }, []);
  return wide;
}
