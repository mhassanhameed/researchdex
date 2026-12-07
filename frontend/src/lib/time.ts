const relative = new Intl.RelativeTimeFormat(undefined, { numeric: "auto" });
const absolute = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });

const STEPS: [Intl.RelativeTimeFormatUnit, number][] = [
  ["minute", 60],
  ["hour", 3600],
  ["day", 86400],
];

/** "5 minutes ago", "yesterday"; a plain date once it is more than a week old. */
export function timeAgo(iso: string, now: number = Date.now()): string {
  const then = Date.parse(iso);
  if (Number.isNaN(then)) return "";
  const seconds = Math.round((then - now) / 1000);
  const age = Math.abs(seconds);
  if (age < 45) return "just now";
  if (age > 7 * 86400) return absolute.format(new Date(then));
  let unit: Intl.RelativeTimeFormatUnit = "minute";
  let size = 60;
  for (const [name, length] of STEPS) {
    if (age >= length) {
      unit = name;
      size = length;
    }
  }
  return relative.format(Math.round(seconds / size), unit);
}

export const fullDate = (iso: string) => absolute.format(new Date(iso));
