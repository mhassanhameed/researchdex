import { CircleCheck, CircleAlert, X } from "lucide-react";
import { create } from "zustand";
import { cn } from "@/lib/cn";

interface ToastItem {
  id: number;
  message: string;
  tone: "success" | "danger" | "neutral";
}

interface ToastStore {
  items: ToastItem[];
  push: (message: string, tone?: ToastItem["tone"]) => void;
  dismiss: (id: number) => void;
}

let next = 1;

export const useToasts = create<ToastStore>((set, get) => ({
  items: [],
  push: (message, tone = "neutral") => {
    const id = next++;
    set({ items: [...get().items, { id, message, tone }].slice(-3) });
    setTimeout(() => get().dismiss(id), 4000);
  },
  dismiss: (id) => set({ items: get().items.filter((t) => t.id !== id) }),
}));

export const toast = (message: string, tone?: ToastItem["tone"]) =>
  useToasts.getState().push(message, tone);

/** Announced politely; never steals focus. */
export function Toaster() {
  const { items, dismiss } = useToasts();
  return (
    <div
      aria-live="polite"
      className="pointer-events-none fixed inset-x-3 bottom-3 z-50 grid justify-items-center gap-2 sm:inset-x-auto sm:right-4 sm:bottom-4 sm:justify-items-end"
    >
      {items.map((t) => (
        <div
          key={t.id}
          role="status"
          className={cn(
            "pointer-events-auto flex max-w-sm animate-slide-in items-center gap-2 rounded-lg border bg-inverse py-2 pr-1.5 pl-3 text-sm text-on-inverse shadow-lg",
            "border-inverse-line",
          )}
        >
          {t.tone === "success" ? (
            <CircleCheck aria-hidden className="check-pop size-4 text-success-on-inverse" />
          ) : t.tone === "danger" ? (
            <CircleAlert aria-hidden className="size-4 text-danger-on-inverse" />
          ) : null}
          <span>{t.message}</span>
          <button
            type="button"
            onClick={() => dismiss(t.id)}
            className="grid size-8 place-items-center rounded-md text-on-inverse/70 hover:bg-on-inverse/10 hover:text-on-inverse"
            aria-label="Dismiss"
          >
            <X aria-hidden className="size-4" />
          </button>
        </div>
      ))}
    </div>
  );
}
