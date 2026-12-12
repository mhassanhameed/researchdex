import { queryOptions } from "@tanstack/react-query";
import type { EvaluationData } from "@/screens/EvaluationScreen";

/** The committed Stage 7 results (public/evaluation/stage7.json), read as they are. */
export const evaluationQuery = queryOptions({
  queryKey: ["evaluation", 7],
  queryFn: async () => {
    const response = await fetch("/evaluation/stage7.json");
    if (!response.ok) throw new Error("The evaluation results are not available.");
    return (await response.json()) as EvaluationData;
  },
  staleTime: Infinity,
});

/** How many checks met, missed or were not judged: counted from the file, never typed in. */
export function tally(data: EvaluationData): {
  met: number;
  missed: number;
  notJudged: number;
  total: number;
} {
  const metrics = data.rows.flatMap((r) => r.metrics);
  return {
    met: metrics.filter((m) => m.met === true).length,
    missed: metrics.filter((m) => m.met === false).length,
    notJudged: metrics.filter((m) => m.met === null).length,
    total: metrics.length,
  };
}
