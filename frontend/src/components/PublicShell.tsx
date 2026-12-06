import { Link } from "@tanstack/react-router";
import type { ReactNode } from "react";
import { Logo } from "@/components/Logo";
import { Button } from "@/components/ui/button";
import { TooltipProvider } from "@/components/ui/tooltip";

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
            <div className="ml-auto">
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
