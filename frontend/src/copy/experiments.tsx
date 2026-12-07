import { createContext, useCallback, useContext, type ReactNode } from "react";

/** `{experiment id: readable name}`, read by the server from the plan's values. */
export type ExperimentNames = Readonly<Record<string, string>>;

const NONE: ExperimentNames = {};
const Context = createContext<ExperimentNames>(NONE);

/** Gives everything below it the names to use for experiments instead of their ids. */
export function ExperimentNamesProvider({
  names,
  children,
}: {
  names: ExperimentNames | null | undefined;
  children: ReactNode;
}) {
  return <Context.Provider value={names ?? NONE}>{children}</Context.Provider>;
}

/**
 * The name to show for an experiment id: "64 hidden units", never "mlp_h64". Without a plan to
 * read a name from (a paper not yet planned), the id's own words are shown, spaced out. The id
 * itself belongs in Technical details only.
 */
export function experimentName(names: ExperimentNames, id: string | null | undefined): string {
  if (!id) return "the experiment";
  return names[id] ?? id.replace(/[_-]+/g, " ").trim();
}

export const sentenceCase = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);

/** `(id) => name` from the nearest provider. */
export function useExperimentName(): (id: string | null | undefined) => string {
  const names = useContext(Context);
  return useCallback((id) => experimentName(names, id), [names]);
}

/** The experiment id inside a plan entry key ("mlp_h64:L3:reproduce"). */
export const experimentId = (entryKey: string | null | undefined): string | null =>
  entryKey?.split(":")[0] || null;
