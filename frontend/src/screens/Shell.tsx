import { useMutation, useQueryClient, useSuspenseQuery } from "@tanstack/react-query";
import { Link, Outlet, useNavigate } from "@tanstack/react-router";
import { LogOut } from "lucide-react";
import type { ReactNode } from "react";
import { api, meQuery } from "@/api/client";
import { Logo } from "@/components/Logo";
import { Button } from "@/components/ui/button";
import { Toaster } from "@/components/ui/toast";
import { TooltipProvider } from "@/components/ui/tooltip";
import { DEMO } from "@/demo/demo";
import { DemoBanner } from "@/demo/DemoBanner";

function NavLink({ to, children }: { to: "/" | "/evaluation" | "/ops"; children: ReactNode }) {
  return (
    <Link
      to={to}
      activeOptions={{ exact: to === "/" }}
      className="inline-flex min-h-11 shrink-0 items-center rounded-md px-2.5 text-sm whitespace-nowrap font-medium text-muted transition-colors hover:bg-n-100 hover:text-ink data-[status=active]:text-ink sm:min-h-8"
    >
      {children}
    </Link>
  );
}

/** The frame around every signed-in page. */
export function Shell() {
  const { data } = useSuspenseQuery(meQuery);
  const client = useQueryClient();
  const navigate = useNavigate();
  const logout = useMutation({
    mutationFn: api.logout,
    onSuccess: async () => {
      client.clear();
      await navigate({ to: "/login" });
    },
  });

  return (
    <TooltipProvider>
      <div className="min-h-dvh">
        <a
          href="#main"
          className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50 focus:rounded-md focus:bg-surface focus:px-3 focus:py-2 focus:shadow-md"
        >
          Skip to content
        </a>
        <DemoBanner />
        <header className="sticky top-0 z-30 border-b border-line bg-surface/90 backdrop-blur supports-[backdrop-filter]:bg-surface/75">
          <div className="mx-auto flex h-14 max-w-6xl items-center gap-2 px-4 sm:gap-4 sm:px-6">
            <Link
              to="/"
              className="mr-1 inline-flex min-h-11 shrink-0 items-center rounded-md"
              aria-label="ResearchDex, your studies"
            >
              {/* An admin has a third link: on a phone the mark alone leaves room for it. */}
              <Logo compact={data.user.role === "admin"} />
            </Link>
            <nav aria-label="Main" className="flex min-w-0 items-center gap-0.5">
              <NavLink to="/">Studies</NavLink>
              <NavLink to="/evaluation">Evaluation</NavLink>
              {data.user.role === "admin" ? <NavLink to="/ops">Ops</NavLink> : null}
            </nav>
            <div className="ml-auto flex min-w-0 items-center gap-2">
              <span
                className="hidden max-w-64 truncate text-sm text-muted md:inline"
                title={`${data.user.email}, signed in with ${data.method === "google" ? "Google" : "email and password"}`}
                data-testid="account"
              >
                {data.user.email}
                {DEMO ? null : (
                  <span className="text-faint">
                    {" "}
                    · {data.method === "google" ? "Google" : "Password"}
                  </span>
                )}
              </span>
              {DEMO ? null : (
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => logout.mutate()}
                  disabled={logout.isPending}
                  aria-label="Log out"
                >
                  <LogOut aria-hidden />
                  <span className="hidden sm:inline">Log out</span>
                </Button>
              )}
            </div>
          </div>
        </header>
        <main id="main" className="mx-auto max-w-6xl px-4 pt-6 pb-16 sm:px-6 sm:pt-8">
          <Outlet />
        </main>
        <Toaster />
      </div>
    </TooltipProvider>
  );
}
