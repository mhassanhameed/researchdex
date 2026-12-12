import { Link } from "@tanstack/react-router";
import { Monitor, Moon, Sun } from "lucide-react";
import type { ReactNode } from "react";
import { Logo } from "@/components/Logo";
import { Button } from "@/components/ui/button";
import { TooltipProvider } from "@/components/ui/tooltip";
import { useTheme, type ThemeChoice } from "@/theme/theme";

const NEXT: Record<ThemeChoice, ThemeChoice> = { system: "light", light: "dark", dark: "system" };
const ICON = { system: Monitor, light: Sun, dark: Moon } as const;
const NAME: Record<ThemeChoice, string> = { system: "System", light: "Light", dark: "Dark" };

/** One button that steps through System, Light and Dark (public pages have no account menu). */
export function ThemeButton() {
  const { choice, setChoice } = useTheme();
  const Icon = ICON[choice];
  return (
    <button
      type="button"
      onClick={() => setChoice(NEXT[choice])}
      aria-label={`Theme: ${NAME[choice]}. Switch to ${NAME[NEXT[choice]]}.`}
      title={`Theme: ${NAME[choice]}`}
      data-testid="theme-button"
      className="grid size-11 place-items-center rounded-md text-ink-soft transition-colors hover:bg-n-100 hover:text-ink active:bg-n-150 sm:size-9"
    >
      <Icon aria-hidden className="size-4" />
    </button>
  );
}

/** The frame for pages anyone can open (evaluation, shared reports). */
export function PublicShell({ children, note }: { children: ReactNode; note?: ReactNode }) {
  return (
    <TooltipProvider>
      <div className="min-h-dvh">
        <header className="border-b border-line bg-surface">
          <div className="mx-auto flex h-14 max-w-6xl items-center gap-3 px-4 sm:px-6">
            <Link
              to="/evaluation"
              className="inline-flex min-h-11 items-center"
              aria-label="ResearchDex"
            >
              <Logo />
            </Link>
            {note ? <span className="hidden text-sm text-muted sm:inline">{note}</span> : null}
            <div className="ml-auto flex items-center gap-2">
              <ThemeButton />
              <Button variant="secondary" size="sm" asChild>
                {/* No /auth/me call on public pages: "/" sends a logged-out visitor to the login. */}
                <Link to="/">Open ResearchDex</Link>
              </Button>
            </div>
          </div>
        </header>
        <main id="main" className="mx-auto max-w-6xl px-4 pt-6 pb-16 sm:px-6 sm:pt-10">
          {children}
        </main>
      </div>
    </TooltipProvider>
  );
}
