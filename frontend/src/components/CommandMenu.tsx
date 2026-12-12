import * as Primitive from "@radix-ui/react-dialog";
import { useQuery } from "@tanstack/react-query";
import { useNavigate, useRouterState } from "@tanstack/react-router";
import {
  BarChart3,
  CornerDownLeft,
  FileText,
  FlaskConical,
  LayoutGrid,
  Monitor,
  Moon,
  Plus,
  Search,
  Shield,
  Sun,
  type LucideIcon,
} from "lucide-react";
import { useEffect, useId, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { studiesQuery } from "@/api/client";
import { label, studyStatus } from "@/copy/terms";
import { cn } from "@/lib/cn";
import { TAB_LABELS, TABS, type TabId } from "@/study/tabs";
import { useTheme, type ThemeChoice } from "@/theme/theme";
import { create } from "zustand";

/** Open state, shared by the header button, the keyboard shortcut and the menu itself. */
export const useCommandMenu = create<{ open: boolean; setOpen: (open: boolean) => void }>(
  (set) => ({ open: false, setOpen: (open) => set({ open }) }),
);

interface Command {
  id: string;
  group: string;
  label: string;
  hint?: string;
  icon: LucideIcon;
  /** Extra words it answers to. */
  keywords?: string;
  run: () => void;
  /** Text a person typed (a study title): excluded from the plain-language check. */
  userText?: boolean;
}

/** True on Apple keyboards, where the shortcut is ⌘K rather than Ctrl+K. */
export const isMac = () =>
  typeof navigator !== "undefined" && /Mac|iPhone|iPad/.test(navigator.platform || "");

/** Listen for ⌘K / Ctrl+K anywhere in the signed-in app. */
export function useCommandShortcut(): void {
  useEffect(() => {
    const onKey = (event: globalThis.KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        const { open, setOpen } = useCommandMenu.getState();
        setOpen(!open);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
}

function matches(command: Command, query: string): boolean {
  if (!query) return true;
  const hay = `${command.label} ${command.group} ${command.keywords ?? ""}`.toLowerCase();
  return query
    .toLowerCase()
    .split(/\s+/)
    .filter(Boolean)
    .every((word) => hay.includes(word));
}

const THEME_ICON = { light: Sun, dark: Moon, system: Monitor } as const;
const THEME_NAME: Record<ThemeChoice, string> = { system: "System", light: "Light", dark: "Dark" };

/**
 * The command menu (⌘K / Ctrl+K): jump to any study, any tab of the open study or any page;
 * switch the theme; start a new study. An ARIA combobox: type to filter, arrows to move, Enter to
 * go, Escape to close.
 */
export function CommandMenu({ admin }: { admin: boolean }) {
  const { open, setOpen } = useCommandMenu();
  return (
    <Primitive.Root open={open} onOpenChange={setOpen}>
      <Primitive.Portal>
        <Primitive.Overlay className="fixed inset-0 z-40 animate-fade-in bg-scrim backdrop-blur-[2px]" />
        <Primitive.Content
          data-testid="command-menu"
          aria-describedby={undefined}
          className="glass fixed inset-x-3 top-[12dvh] z-50 mx-auto grid max-h-[70dvh] max-w-xl animate-pop-in grid-rows-[auto_1fr_auto] overflow-hidden rounded-xl border border-line-strong shadow-lg focus:outline-none dark:shadow-[var(--shadow-lg),0_0_80px_-30px_var(--color-glow)]"
        >
          <Primitive.Title className="sr-only">Jump to a study, tab or page</Primitive.Title>
          {/* Mounted only while open, so every opening starts from an empty search. */}
          <CommandBody admin={admin} open={open} setOpen={setOpen} />
        </Primitive.Content>
      </Primitive.Portal>
    </Primitive.Root>
  );
}

function CommandBody({
  admin,
  open,
  setOpen,
}: {
  admin: boolean;
  open: boolean;
  setOpen: (open: boolean) => void;
}) {
  const navigate = useNavigate();
  const pathname = useRouterState({ select: (s) => s.location.pathname });
  const { choice, setChoice } = useTheme();
  const studies = useQuery({ ...studiesQuery, enabled: open });
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const listId = useId();
  const list = useRef<HTMLDivElement>(null);
  const studyId = /^\/studies\/([^/]+)/.exec(pathname)?.[1];
  const currentStudy = studyId && studyId !== "new" ? studyId : undefined;

  const commands = useMemo<Command[]>(() => {
    const go = (fn: () => void) => () => {
      setOpen(false);
      fn();
    };
    const all: Command[] = [];
    if (currentStudy) {
      for (const tab of TABS) {
        all.push({
          id: `tab-${tab}`,
          group: "This study",
          label: TAB_LABELS[tab],
          icon: LayoutGrid,
          keywords: "tab",
          run: go(
            () =>
              void navigate({
                to: "/studies/$studyId",
                params: { studyId: currentStudy },
                search: { tab: tab as TabId },
              }),
          ),
        });
      }
    }
    all.push(
      {
        id: "new",
        group: "Pages",
        label: "New study",
        hint: "Upload a paper",
        icon: Plus,
        keywords: "upload create start pdf",
        run: go(() => void navigate({ to: "/studies/new" })),
      },
      {
        id: "studies",
        group: "Pages",
        label: "Studies",
        icon: FileText,
        keywords: "home list",
        run: go(() => void navigate({ to: "/" })),
      },
      {
        id: "evaluation",
        group: "Pages",
        label: "Evaluation",
        icon: BarChart3,
        keywords: "results checks",
        run: go(() => void navigate({ to: "/evaluation" })),
      },
    );
    if (admin) {
      all.push({
        id: "ops",
        group: "Pages",
        label: "Ops",
        icon: Shield,
        keywords: "admin invites spend",
        run: go(() => void navigate({ to: "/ops" })),
      });
    }
    for (const next of ["light", "dark", "system"] as const) {
      if (next === choice) continue;
      all.push({
        id: `theme-${next}`,
        group: "Theme",
        label: `Switch to ${THEME_NAME[next].toLowerCase()} theme`,
        icon: THEME_ICON[next],
        keywords: "theme appearance colour dark light",
        run: go(() => setChoice(next)),
      });
    }
    for (const s of studies.data?.studies ?? []) {
      if (s.id === currentStudy) continue;
      all.push({
        id: `study-${s.id}`,
        group: "Studies",
        label: s.title,
        hint: label(studyStatus, s.status),
        icon: FlaskConical,
        keywords: s.paper_title ?? "",
        userText: true,
        run: go(
          () => void navigate({ to: "/studies/$studyId", params: { studyId: s.id }, search: {} }),
        ),
      });
    }
    return all;
  }, [currentStudy, admin, choice, studies.data, navigate, setChoice, setOpen]);

  const shown = useMemo(
    () => commands.filter((c) => matches(c, query)).slice(0, 40),
    [commands, query],
  );

  useEffect(() => {
    list.current
      ?.querySelector<HTMLElement>(`[data-index="${active}"]`)
      ?.scrollIntoView({ block: "nearest" });
  }, [active]);

  const onKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === "ArrowDown") {
      event.preventDefault();
      setActive((i) => (shown.length ? (i + 1) % shown.length : 0));
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      setActive((i) => (shown.length ? (i - 1 + shown.length) % shown.length : 0));
    } else if (event.key === "Home") {
      event.preventDefault();
      setActive(0);
    } else if (event.key === "End") {
      event.preventDefault();
      setActive(Math.max(0, shown.length - 1));
    } else if (event.key === "Enter") {
      event.preventDefault();
      shown[active]?.run();
    }
  };

  let lastGroup = "";
  return (
    <>
      <div className="flex items-center gap-3 border-b border-line px-4 transition-shadow focus-within:shadow-[inset_0_-1.5px_0_var(--color-accent)]">
        <Search aria-hidden className="size-4 shrink-0 text-accent" />
        {/* Radix focuses this input when the menu opens (the first focusable element). */}
        <input
          role="combobox"
          aria-expanded
          aria-controls={listId}
          aria-autocomplete="list"
          aria-activedescendant={shown[active] ? `${listId}-${shown[active].id}` : undefined}
          aria-label="Search studies, tabs, pages and actions"
          placeholder="Jump to a study, tab or page…"
          value={query}
          onChange={(e) => {
            setQuery(e.target.value);
            setActive(0);
          }}
          onKeyDown={onKeyDown}
          className="min-h-14 w-full bg-transparent text-md text-ink placeholder:text-n-500 focus-visible:outline-none max-sm:text-[16px]"
        />
        <kbd className="hidden shrink-0 rounded border border-line-strong px-1.5 py-0.5 text-[11px] text-muted sm:inline">
          Esc
        </kbd>
      </div>
      <div
        ref={list}
        id={listId}
        role="listbox"
        aria-label="Results"
        className="overflow-y-auto overscroll-contain p-2"
      >
        {shown.length === 0 ? (
          <p className="px-3 py-8 text-center text-sm text-muted">Nothing matches “{query}”.</p>
        ) : (
          shown.map((c, i) => {
            const header = c.group !== lastGroup ? c.group : null;
            lastGroup = c.group;
            return (
              <div key={c.id} role="presentation">
                {header ? (
                  <div role="presentation" className="readout px-3 pt-3 pb-1.5">
                    {header}
                  </div>
                ) : null}
                <div
                  id={`${listId}-${c.id}`}
                  role="option"
                  aria-selected={i === active}
                  tabIndex={-1}
                  data-index={i}
                  onMouseMove={() => setActive(i)}
                  onClick={c.run}
                  onKeyDown={() => undefined}
                  className={cn(
                    "flex min-h-11 cursor-pointer items-center gap-3 rounded-md px-3 text-sm text-ink-soft",
                    i === active && "bg-a-50 text-ink shadow-[inset_2px_0_0_var(--color-accent)]",
                  )}
                >
                  <c.icon
                    aria-hidden
                    className={cn("size-4 shrink-0", i === active ? "text-accent" : "text-faint")}
                  />
                  <span
                    className="min-w-0 flex-1 truncate"
                    data-user-text={c.userText || undefined}
                  >
                    {c.label}
                  </span>
                  {c.hint ? <span className="shrink-0 text-xs text-muted">{c.hint}</span> : null}
                  {i === active ? (
                    <CornerDownLeft aria-hidden className="size-3.5 shrink-0 text-muted" />
                  ) : null}
                </div>
              </div>
            );
          })
        )}
      </div>
      <div className="hidden items-center gap-4 border-t border-line px-4 py-2 text-xs text-muted sm:flex">
        <span>
          <kbd className="font-mono">↑ ↓</kbd> to move
        </span>
        <span>
          <kbd className="font-mono">Enter</kbd> to open
        </span>
        <span className="ml-auto">
          <kbd className="font-mono">{isMac() ? "⌘" : "Ctrl"} K</kbd> anywhere
        </span>
      </div>
    </>
  );
}
