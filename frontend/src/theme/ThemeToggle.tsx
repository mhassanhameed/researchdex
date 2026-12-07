import { Monitor, Moon, Sun } from "lucide-react";
import { MenuRadio } from "@/components/ui/menu";
import { cn } from "@/lib/cn";
import { useTheme, type ThemeChoice } from "./theme";

const OPTIONS: { value: ThemeChoice; label: string; Icon: typeof Sun }[] = [
  { value: "system", label: "System", Icon: Monitor },
  { value: "light", label: "Light", Icon: Sun },
  { value: "dark", label: "Dark", Icon: Moon },
];

/** System / Light / Dark, as three exclusive choices. `menu` uses menu roles inside a Menu. */
export function ThemeToggle({ menu = false, className }: { menu?: boolean; className?: string }) {
  const { choice, setChoice } = useTheme();
  const box = cn("flex gap-0.5 rounded-lg bg-n-100 p-0.5", className);
  if (menu) {
    return (
      <div role="group" aria-label="Theme" className={box} data-testid="theme-toggle">
        {OPTIONS.map(({ value, label, Icon }) => (
          <MenuRadio key={value} checked={choice === value} onSelect={() => setChoice(value)}>
            <Icon aria-hidden />
            {label}
          </MenuRadio>
        ))}
      </div>
    );
  }
  return (
    <div role="radiogroup" aria-label="Theme" className={box} data-testid="theme-toggle">
      {OPTIONS.map(({ value, label, Icon }) => (
        <button
          key={value}
          type="button"
          role="radio"
          aria-checked={choice === value}
          onClick={() => setChoice(value)}
          className={cn(
            "inline-flex min-h-11 flex-1 items-center justify-center gap-1 rounded-md px-1.5 text-sm font-medium whitespace-nowrap text-muted transition-colors hover:text-ink focus-visible:-outline-offset-2 active:bg-n-150 sm:min-h-8 [&_svg]:size-4",
            choice === value && "bg-surface text-ink shadow-sm",
          )}
        >
          <Icon aria-hidden />
          {label}
        </button>
      ))}
    </div>
  );
}
