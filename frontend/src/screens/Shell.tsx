import * as Sheet from "@radix-ui/react-dialog";
import { useMutation, useQueryClient, useSuspenseQuery } from "@tanstack/react-query";
import { Link, Outlet, useNavigate, useRouterState } from "@tanstack/react-router";
import { LogOut, Menu as MenuIcon, Search, X } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { api, meQuery } from "@/api/client";
import { CommandMenu, isMac, useCommandMenu, useCommandShortcut } from "@/components/CommandMenu";
import { Logo } from "@/components/Logo";
import { Menu, MenuDivider, MenuItem } from "@/components/ui/menu";
import { Toaster } from "@/components/ui/toast";
import { TooltipProvider } from "@/components/ui/tooltip";
import { DEMO } from "@/demo/demo";
import { DemoBanner } from "@/demo/DemoBanner";
import { ThemeToggle } from "@/theme/ThemeToggle";

type NavTarget = "/" | "/evaluation" | "/ops";

/** Two letters for the avatar, from the part of the address before the @. */
export function initials(email: string): string {
  const parts = (email.split("@")[0] ?? "").split(/[^\p{L}\p{N}]+/u).filter(Boolean);
  const [first = "", second = ""] = parts;
  const letters = second ? `${first.charAt(0)}${second.charAt(0)}` : first.slice(0, 2);
  return (letters || "?").toUpperCase();
}

/** How this session signed in, as a sentence (ADR 0017). */
export const signedInWith = (method: string) =>
  method === "google" ? "Signed in with Google" : "Signed in with email and password";

function NavLink({ to, children }: { to: NavTarget; children: ReactNode }) {
  return (
    <Link
      to={to}
      activeOptions={{ exact: to === "/" }}
      className="relative inline-flex min-h-8 shrink-0 items-center rounded-md px-2.5 text-sm font-medium whitespace-nowrap text-muted transition-colors hover:text-ink active:bg-n-150 data-[status=active]:text-ink data-[status=active]:after:absolute data-[status=active]:after:inset-x-2.5 data-[status=active]:after:-bottom-[13px] data-[status=active]:after:h-0.5 data-[status=active]:after:rounded-full data-[status=active]:after:bg-signal data-[status=active]:after:shadow-[0_0_10px_var(--color-glow)]"
    >
      {children}
    </Link>
  );
}

function Avatar({ email }: { email: string }) {
  return (
    <span
      aria-hidden
      className="grid size-8 place-items-center rounded-full bg-signal-fill text-xs font-semibold tracking-wide text-on-signal shadow-[0_0_0_1.5px_var(--color-accent),0_0_14px_-4px_var(--color-glow)]"
    >
      {initials(email)}
    </span>
  );
}

function Identity({ email, method }: { email: string; method: string }) {
  return (
    <div className="grid min-w-0 gap-0.5" data-testid="account">
      <span className="truncate text-sm font-medium text-ink" title={email}>
        {email}
      </span>
      <span className="text-xs text-muted">
        {DEMO ? "Offline mode: nothing is sent anywhere" : signedInWith(method)}
      </span>
    </div>
  );
}

/** The header's search field: opens the command menu. */
function SearchButton() {
  const setOpen = useCommandMenu((s) => s.setOpen);
  return (
    <button
      type="button"
      onClick={() => setOpen(true)}
      data-testid="command-button"
      aria-label="Search and jump (Ctrl K)"
      aria-keyshortcuts="Control+K Meta+K"
      className="ml-auto hidden min-h-9 w-56 items-center gap-2 rounded-md border border-line-strong bg-surface/60 px-2.5 text-sm text-muted shadow-xs transition-[border-color,box-shadow,color] hover:border-a-300 hover:text-ink hover:shadow-[0_0_18px_-6px_var(--color-glow)] md:flex"
    >
      <Search aria-hidden className="size-4 text-faint" />
      <span className="flex-1 text-left">Jump to…</span>
      <kbd className="rounded border border-line-strong bg-raised px-1.5 font-mono text-[11px] text-muted">
        {isMac() ? "⌘K" : "Ctrl K"}
      </kbd>
    </button>
  );
}

/** The frame around every signed-in page. */
export function Shell({ children }: { children?: ReactNode } = {}) {
  const { data } = useSuspenseQuery(meQuery);
  const client = useQueryClient();
  const navigate = useNavigate();
  const [sheet, setSheet] = useState(false);
  const pathname = useRouterState({ select: (st) => st.location.pathname });
  const openCommands = useCommandMenu((st) => st.setOpen);
  useCommandShortcut();
  // The sheet exists only on a narrow screen. Turned or widened past that, it must close, or
  // its scroll lock and focus trap would stay with nothing to show.
  useEffect(() => {
    const wide = window.matchMedia("(min-width: 640px)");
    const close = () => {
      if (wide.matches) setSheet(false);
    };
    wide.addEventListener("change", close);
    return () => wide.removeEventListener("change", close);
  }, []);
  const logout = useMutation({
    mutationFn: api.logout,
    onSuccess: async () => {
      client.clear();
      await navigate({ to: "/login" });
    },
  });

  const links: { to: NavTarget; label: string }[] = [
    { to: "/", label: "Studies" },
    { to: "/evaluation", label: "Evaluation" },
    ...(data.user.role === "admin" ? [{ to: "/ops" as const, label: "Ops" }] : []),
  ];
  const { email } = data.user;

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
        <header className="glass sticky top-0 z-30 border-b border-line">
          <div className="mx-auto flex h-14 max-w-6xl items-center gap-4 px-4 sm:px-6">
            <Link
              to="/"
              className="inline-flex min-h-11 shrink-0 items-center rounded-md"
              aria-label="ResearchDex, your studies"
            >
              <Logo />
            </Link>
            <nav aria-label="Main" className="hidden min-w-0 items-center gap-0.5 sm:flex">
              {links.map((link) => (
                <NavLink key={link.to} to={link.to}>
                  {link.label}
                </NavLink>
              ))}
            </nav>

            <SearchButton />
            {/* Wide screens: the avatar opens the account menu. */}
            <Menu
              className="ml-auto hidden sm:block md:ml-0"
              label="Account"
              testId="account-menu"
              triggerClassName="grid size-9 place-items-center rounded-full transition-shadow hover:ring-2 hover:ring-a-200 focus-visible:outline-offset-2 aria-expanded:ring-2 aria-expanded:ring-a-200"
              trigger={<Avatar email={email} />}
            >
              <div className="flex w-64 items-center gap-2.5 px-2.5 py-2">
                <Avatar email={email} />
                <Identity email={email} method={data.method} />
              </div>
              <MenuDivider />
              <div className="grid gap-1.5 px-1.5 py-1">
                <span className="px-1 text-xs font-medium text-muted" id="theme-label">
                  Theme
                </span>
                <ThemeToggle menu />
              </div>
              {DEMO ? null : (
                <>
                  <MenuDivider />
                  <MenuItem onSelect={() => logout.mutate()} disabled={logout.isPending}>
                    <LogOut aria-hidden />
                    Log out
                  </MenuItem>
                </>
              )}
            </Menu>

            {/* A phone: a search button, and one button that opens the pages and the account. */}
            <button
              type="button"
              onClick={() => openCommands(true)}
              aria-label="Search and jump"
              className="ml-auto grid size-11 place-items-center rounded-md text-ink-soft transition-colors hover:bg-n-100 hover:text-ink active:bg-n-150 md:hidden"
            >
              <Search aria-hidden className="size-5" />
            </button>
            <Sheet.Root open={sheet} onOpenChange={setSheet}>
              <Sheet.Trigger
                className="grid size-11 place-items-center rounded-md text-ink-soft transition-colors hover:bg-n-100 hover:text-ink active:bg-n-150 sm:hidden"
                aria-label="Menu"
                data-testid="nav-sheet-button"
              >
                <MenuIcon aria-hidden className="size-5" />
              </Sheet.Trigger>
              <Sheet.Portal>
                <Sheet.Overlay className="fixed inset-0 z-40 animate-fade-in bg-scrim sm:hidden" />
                <Sheet.Content
                  data-testid="nav-sheet"
                  className="glass fixed inset-x-0 top-0 z-50 grid animate-fade-in gap-4 rounded-b-xl border-b border-line px-4 pt-1.5 pb-5 shadow-lg focus:outline-none sm:hidden"
                >
                  <div className="flex h-11 items-center justify-between">
                    <Sheet.Title className="text-md font-semibold">Menu</Sheet.Title>
                    <Sheet.Description className="sr-only">
                      Pages, theme and your account
                    </Sheet.Description>
                    <Sheet.Close
                      className="grid size-11 place-items-center rounded-md text-muted hover:bg-n-100 hover:text-ink active:bg-n-150"
                      aria-label="Close menu"
                    >
                      <X aria-hidden className="size-5" />
                    </Sheet.Close>
                  </div>
                  <nav aria-label="Main" className="grid gap-1">
                    {links.map((link) => (
                      <Link
                        key={link.to}
                        to={link.to}
                        activeOptions={{ exact: link.to === "/" }}
                        onClick={() => setSheet(false)}
                        className="flex min-h-12 items-center rounded-md px-3 text-md font-medium text-ink-soft transition-colors hover:bg-n-100 hover:text-ink active:bg-n-150 data-[status=active]:bg-accent-soft data-[status=active]:text-accent"
                      >
                        {link.label}
                      </Link>
                    ))}
                  </nav>
                  <div className="grid gap-1.5 border-t border-line pt-4">
                    <span className="text-xs font-medium text-muted">Theme</span>
                    <ThemeToggle />
                  </div>
                  <div className="flex items-center gap-3 border-t border-line pt-4">
                    <Avatar email={email} />
                    <Identity email={email} method={data.method} />
                  </div>
                  {DEMO ? null : (
                    <button
                      type="button"
                      onClick={() => logout.mutate()}
                      disabled={logout.isPending}
                      className="flex min-h-12 items-center gap-2 rounded-md border border-line-strong px-3 text-md font-medium text-ink transition-colors hover:bg-n-50 active:bg-n-100 disabled:opacity-50"
                    >
                      <LogOut aria-hidden className="size-4 text-muted" />
                      Log out
                    </button>
                  )}
                </Sheet.Content>
              </Sheet.Portal>
            </Sheet.Root>
          </div>
        </header>
        <main id="main" className="mx-auto max-w-6xl px-4 pt-6 pb-16 sm:px-6 sm:pt-8">
          {/* A new page fades up into place (one short transition; none with reduced motion). */}
          <div key={pathname} className="animate-fade-in">
            {children ?? <Outlet />}
          </div>
        </main>
        <CommandMenu admin={data.user.role === "admin"} />
        <Toaster />
      </div>
    </TooltipProvider>
  );
}
