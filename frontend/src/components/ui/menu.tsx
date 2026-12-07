import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useId,
  useRef,
  useState,
  type ComponentProps,
  type KeyboardEvent,
  type ReactNode,
} from "react";
import { cn } from "@/lib/cn";

const MenuContext = createContext<{ close: () => void }>({ close: () => {} });

/**
 * A button that opens a small menu (WAI-ARIA menu button). Arrow keys, Home and End move between
 * items; Escape closes and returns focus to the button; a click outside closes.
 */
export function Menu({
  trigger,
  label,
  children,
  align = "end",
  className,
  triggerClassName,
  testId,
}: {
  /** What the button shows. */
  trigger: ReactNode;
  /** The button's accessible name. */
  label: string;
  children: ReactNode;
  align?: "start" | "end";
  className?: string;
  triggerClassName?: string;
  testId?: string;
}) {
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const list = useRef<HTMLDivElement>(null);
  const id = useId();

  const close = useCallback(() => {
    setOpen(false);
    button.current?.focus();
  }, []);

  const items = () =>
    Array.from(
      list.current?.querySelectorAll<HTMLElement>(
        '[role="menuitem"]:not([aria-disabled="true"]),[role="menuitemradio"]',
      ) ?? [],
    );

  useEffect(() => {
    if (!open) return;
    items()[0]?.focus();
    const outside = (event: PointerEvent) => {
      if (!root.current?.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener("pointerdown", outside);
    return () => document.removeEventListener("pointerdown", outside);
  }, [open]);

  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    const all = items();
    const at = all.indexOf(document.activeElement as HTMLElement);
    const move = (index: number) => {
      event.preventDefault();
      all[(index + all.length) % all.length]?.focus();
    };
    if (event.key === "Escape") {
      event.preventDefault();
      close();
    } else if (event.key === "ArrowDown") move(at + 1);
    else if (event.key === "ArrowUp") move(at - 1);
    else if (event.key === "Home") move(0);
    else if (event.key === "End") move(all.length - 1);
    else if (event.key === "Tab") setOpen(false);
  };

  return (
    <div ref={root} className={cn("relative", className)}>
      <button
        ref={button}
        type="button"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls={open ? id : undefined}
        aria-label={label}
        data-testid={testId}
        onClick={() => setOpen(!open)}
        onKeyDown={(event) => {
          if (event.key === "ArrowDown" && !open) {
            event.preventDefault();
            setOpen(true);
          }
        }}
        className={triggerClassName}
      >
        {trigger}
      </button>
      {open ? (
        // The menu handles keys for its items; the items themselves are the controls.
        // eslint-disable-next-line jsx-a11y/interactive-supports-focus
        <div
          ref={list}
          id={id}
          role="menu"
          aria-label={label}
          onKeyDown={onKeyDown}
          className={cn(
            "absolute top-full z-40 mt-1.5 grid min-w-56 animate-pop-in gap-0.5 rounded-lg border border-line-strong bg-surface p-1 shadow-lg",
            align === "end" ? "right-0 origin-top-right" : "left-0 origin-top-left",
          )}
        >
          <MenuContext.Provider value={{ close }}>{children}</MenuContext.Provider>
        </div>
      ) : null}
    </div>
  );
}

const ITEM =
  "flex min-h-11 w-full items-center gap-2 rounded-md px-2.5 text-left text-sm text-ink transition-colors hover:bg-n-100 focus-visible:bg-n-100 focus-visible:-outline-offset-2 active:bg-n-150 aria-disabled:pointer-events-none aria-disabled:opacity-50 sm:min-h-9 [&_svg]:size-4 [&_svg]:shrink-0 [&_svg]:text-muted";

export function MenuItem({
  onSelect,
  tone,
  className,
  children,
  disabled,
  ...props
}: Omit<ComponentProps<"button">, "onSelect"> & {
  onSelect: () => void;
  tone?: "danger";
}) {
  const { close } = useContext(MenuContext);
  return (
    <button
      type="button"
      role="menuitem"
      tabIndex={-1}
      aria-disabled={disabled || undefined}
      onClick={() => {
        if (disabled) return;
        close();
        onSelect();
      }}
      className={cn(ITEM, tone === "danger" && "text-danger [&_svg]:text-danger", className)}
      {...props}
    >
      {children}
    </button>
  );
}

/** One of a set of exclusive choices; choosing one keeps the menu open so the change is seen. */
export function MenuRadio({
  checked,
  onSelect,
  children,
}: {
  checked: boolean;
  onSelect: () => void;
  children: ReactNode;
}) {
  return (
    <button
      type="button"
      role="menuitemradio"
      aria-checked={checked}
      tabIndex={-1}
      onClick={onSelect}
      className={cn(
        "inline-flex min-h-11 flex-1 items-center justify-center gap-1 rounded-md px-1.5 text-sm font-medium whitespace-nowrap text-muted transition-colors hover:text-ink focus-visible:-outline-offset-2 active:bg-n-150 sm:min-h-8 [&_svg]:size-4",
        checked && "bg-surface text-ink shadow-sm",
      )}
    >
      {children}
    </button>
  );
}

export function MenuSection({ label, children }: { label?: string; children: ReactNode }) {
  return (
    <div role="group" aria-label={label} className="grid gap-0.5">
      {label ? <p className="px-2.5 pt-1.5 text-xs font-medium text-muted">{label}</p> : null}
      {children}
    </div>
  );
}

export function MenuDivider() {
  return <div role="separator" className="-mx-1 my-1 h-px bg-line" />;
}
