import { useQuery } from "@tanstack/react-query";
import { useRouterState } from "@tanstack/react-router";
import { CircleAlert } from "lucide-react";
import { DEMO, loadManifest, type DemoManifest } from "./demo";

const day = new Intl.DateTimeFormat(undefined, { dateStyle: "medium" });

/** The recording line for the Study on screen, or for every Study in the bundle. */
export function bannerText(manifest: DemoManifest | null, pathname: string): string {
  if (!manifest) return "Offline demo: recorded earlier; nothing runs live.";
  const id = /^\/studies\/([^/]+)/.exec(pathname)?.[1];
  const study = manifest.studies.find((s) => s.id === id);
  if (study) {
    return (
      `Offline demo: recorded on ${day.format(new Date(study.recorded_at))}, ` +
      `${study.hardware}; nothing runs live.`
    );
  }
  const dates = manifest.studies.map((s) => Date.parse(s.recorded_at)).filter(Number.isFinite);
  const range =
    dates.length === 0
      ? "earlier"
      : `between ${day.format(Math.min(...dates))} and ${day.format(Math.max(...dates))}`;
  return `Offline demo: ${manifest.studies.length} Studies recorded ${range}; nothing runs live.`;
}

/** Non-negotiable 7: the offline demo always says that it is a recording. */
export function DemoBanner() {
  const pathname = useRouterState({ select: (state) => state.location.pathname });
  const { data } = useQuery({ queryKey: ["demo-manifest"], queryFn: loadManifest, enabled: DEMO });
  if (!DEMO) return null;
  return (
    <p
      role="status"
      data-testid="demo-banner"
      className="sticky top-0 z-20 flex items-start gap-2 border-b border-line bg-sim-bg px-4 py-2 text-sm text-sim-ink"
    >
      <CircleAlert aria-hidden className="mt-0.5 size-4 shrink-0" />
      <span>{bannerText(data ?? null, pathname)}</span>
    </p>
  );
}
