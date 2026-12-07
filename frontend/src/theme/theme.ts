/**
 * Light, dark or follow the system (UI round 2). The choice is remembered in localStorage; the
 * class on <html> is set before first paint by /theme-init.js and kept in step here.
 */
import { create } from "zustand";

export type ThemeChoice = "system" | "light" | "dark";
export type ResolvedTheme = "light" | "dark";

export const THEME_KEY = "rdx-theme";
export const THEME_CHOICES: readonly ThemeChoice[] = ["system", "light", "dark"];

const systemQuery = () =>
  typeof window !== "undefined" && typeof window.matchMedia === "function"
    ? window.matchMedia("(prefers-color-scheme: dark)")
    : null;

export function readChoice(): ThemeChoice {
  try {
    const stored = window.localStorage.getItem(THEME_KEY);
    return THEME_CHOICES.includes(stored as ThemeChoice) ? (stored as ThemeChoice) : "system";
  } catch {
    return "system"; // storage blocked: follow the system
  }
}

export function resolve(choice: ThemeChoice): ResolvedTheme {
  if (choice !== "system") return choice;
  return systemQuery()?.matches ? "dark" : "light";
}

function paint(choice: ThemeChoice, resolved: ResolvedTheme) {
  const root = document.documentElement;
  root.classList.add("theme-switching");
  root.classList.toggle("dark", resolved === "dark");
  root.dataset.theme = choice;
  document
    .querySelector('meta[name="theme-color"]')
    ?.setAttribute("content", token(resolved === "dark" ? "--color-paper" : "--color-accent"));
  // Two frames: the new colours are painted before transitions come back.
  requestAnimationFrame(() =>
    requestAnimationFrame(() => root.classList.remove("theme-switching")),
  );
}

interface ThemeStore {
  choice: ThemeChoice;
  resolved: ResolvedTheme;
  setChoice: (choice: ThemeChoice) => void;
}

export const useTheme = create<ThemeStore>((set) => ({
  choice: readChoice(),
  resolved: resolve(readChoice()),
  setChoice: (choice) => {
    try {
      window.localStorage.setItem(THEME_KEY, choice);
    } catch {
      // Not remembered, but still applied for this visit.
    }
    const resolved = resolve(choice);
    paint(choice, resolved);
    set({ choice, resolved });
  },
}));

/** Follow the system while the choice is "system". Call once at start-up. */
export function watchSystemTheme(): () => void {
  const query = systemQuery();
  const state = useTheme.getState();
  paint(state.choice, state.resolved);
  if (!query) return () => {};
  const onChange = () => {
    const { choice } = useTheme.getState();
    if (choice !== "system") return;
    const resolved = resolve("system");
    paint("system", resolved);
    useTheme.setState({ resolved });
  };
  query.addEventListener("change", onChange);
  return () => query.removeEventListener("change", onChange);
}

/** A design token's current value, for libraries that need a colour string (charts). */
export function token(name: string): string {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}
