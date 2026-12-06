import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Send, Sparkles } from "lucide-react";
import { useState, type FormEvent } from "react";
import { api, questionsQuery, type Evidence, type Question } from "@/api/client";
import { ErrorNote } from "@/components/ErrorNote";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { inputClass } from "@/components/ui/field";
import { Skeleton } from "@/components/ui/skeleton";
import { DEMO, REFUSAL } from "@/demo/demo";
import { EvidenceLink } from "./shared";

export const NOT_FOUND = "I couldn't find this in the paper.";

function Answer({ q, studyId }: { q: Question; studyId: string }) {
  if (q.status === "pending") {
    return (
      <div className="grid gap-1.5" role="status">
        <span className="sr-only">Looking in the paper…</span>
        <Skeleton className="h-3.5 w-full" />
        <Skeleton className="h-3.5 w-3/4" />
      </div>
    );
  }
  if (q.status === "failed") {
    return (
      <p className="text-sm text-muted">
        This question couldn&apos;t be answered right now. Try again later.
      </p>
    );
  }
  if (!q.found || q.answer.length === 0) {
    return (
      <p className="text-sm text-muted" data-testid="answer-not-found">
        {NOT_FOUND}
      </p>
    );
  }
  return (
    <p className="text-sm leading-relaxed text-ink" data-testid="answer">
      {q.answer.map((s, i) => (
        <span key={i}>
          {s.text}{" "}
          {s.evidence_id ? (
            <EvidenceLink
              inline
              studyId={studyId}
              evidenceId={s.evidence_id}
              page={s.page}
              quote={s.quote}
            />
          ) : null}{" "}
        </span>
      ))}
    </p>
  );
}

/** Questions are answered from the paper's own words; every sentence links to its page. */
export function AskPanel({
  studyId,
  suggestions,
}: {
  studyId: string;
  suggestions: string[];
  evidence?: Map<string, Evidence>;
}) {
  const client = useQueryClient();
  const [text, setText] = useState("");
  const list = useQuery(questionsQuery(studyId));
  const ask = useMutation({
    mutationFn: (question: string) => api.ask(studyId, question),
    onSuccess: (created) => {
      setText("");
      client.setQueryData(questionsQuery(studyId).queryKey, (old: Question[] | undefined) => [
        created,
        ...(old ?? []),
      ]);
    },
  });
  const questions = list.data ?? [];
  const asked = new Set(questions.map((q) => q.question.toLowerCase()));

  function submit(event: FormEvent) {
    event.preventDefault();
    const question = text.trim();
    if (question.length >= 3) ask.mutate(question);
  }

  return (
    <Card className="w-full p-5" id="ask">
      <div className="grid gap-4">
        <div className="grid gap-1">
          <h2 className="flex items-center gap-2 text-md font-semibold">
            <Sparkles aria-hidden className="size-4 text-accent" />
            Ask about this paper
          </h2>
          <p className="text-sm text-muted">
            Each sentence of an answer is kept only if its quote is on the cited page and its
            numbers are in that quote; the rest is left out.
          </p>
        </div>
        {DEMO ? (
          <p className="text-xs text-muted">
            {REFUSAL} Questions asked when this study was recorded are shown below.
          </p>
        ) : (
          <form onSubmit={submit} className="flex gap-2" aria-label="Ask a question">
            <label htmlFor="ask-input" className="sr-only">
              Your question
            </label>
            <input
              id="ask-input"
              className={inputClass}
              placeholder="For example: how many times was each experiment repeated?"
              value={text}
              maxLength={500}
              onChange={(e) => setText(e.target.value)}
            />
            <Button
              type="submit"
              loading={ask.isPending}
              disabled={text.trim().length < 3}
              aria-label="Ask"
            >
              <Send aria-hidden />
              <span className="hidden sm:inline">Ask</span>
            </Button>
          </form>
        )}
        {ask.error ? <ErrorNote message={ask.error.message} /> : null}
        {!DEMO && suggestions.some((s) => !asked.has(s.toLowerCase())) ? (
          <div className="flex flex-wrap gap-2" aria-label="Suggested questions">
            {suggestions
              .filter((s) => !asked.has(s.toLowerCase()))
              .slice(0, 5)
              .map((s) => (
                <button
                  key={s}
                  type="button"
                  disabled={ask.isPending}
                  onClick={() => ask.mutate(s)}
                  className="min-h-11 rounded-full border border-line bg-n-50 px-3 text-left text-xs font-medium text-ink-soft hover:border-a-300 hover:bg-a-50 hover:text-ink disabled:opacity-50 sm:min-h-8"
                >
                  {s}
                </button>
              ))}
          </div>
        ) : null}
        {questions.length ? (
          <ol className="grid gap-4 border-t border-line pt-4" aria-label="Questions and answers">
            {questions.map((q) => (
              <li key={q.id} className="grid gap-1.5">
                <p className="text-sm font-medium text-ink">{q.question}</p>
                <Answer q={q} studyId={studyId} />
              </li>
            ))}
          </ol>
        ) : null}
      </div>
    </Card>
  );
}
