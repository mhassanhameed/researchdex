import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { ApiError, WORKING_STATUSES, api, studiesQuery } from "@/api/client";
import { ErrorNote } from "@/components/ErrorNote";
import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/callout";
import { Dialog } from "@/components/ui/dialog";
import { toast } from "@/components/ui/toast";

export interface DeletableStudy {
  id: string;
  title: string;
  status: string;
}

interface Outcome {
  deleted: string[];
  stopping: string[];
  active: string[];
  failed: string[];
}

const SHOWN = 5;
const count = (n: number) => `${n} ${n === 1 ? "study" : "studies"}`;

/** What the toast says, from what the server did with each study. */
export function deleteSummary(outcome: Outcome): { message: string; tone: "success" | "danger" } {
  const parts: string[] = [];
  if (outcome.deleted.length) parts.push(`${count(outcome.deleted.length)} deleted`);
  if (outcome.stopping.length) {
    parts.push(
      `${count(outcome.stopping.length)} stopping, removed as soon as ${
        outcome.stopping.length === 1 ? "its" : "their"
      } runs have stopped`,
    );
  }
  if (outcome.failed.length) parts.push(`${count(outcome.failed.length)} couldn't be deleted`);
  const message = parts.join("; ");
  return {
    message: message ? message.charAt(0).toUpperCase() + message.slice(1) : "Nothing was deleted",
    tone: outcome.failed.length || !parts.length ? "danger" : "success",
  };
}

async function remove(studies: DeletableStudy[], stop: boolean): Promise<Outcome> {
  const outcome: Outcome = { deleted: [], stopping: [], active: [], failed: [] };
  const only = studies.length === 1 ? studies[0] : undefined;
  if (only) {
    try {
      const done = await api.deleteStudy(only.id, stop);
      outcome[done.outcome === "stopping" ? "stopping" : "deleted"].push(only.id);
    } catch (error) {
      if (error instanceof ApiError && error.code === "study_active") outcome.active.push(only.id);
      // Already gone (deleted in another tab): the result the person wanted.
      else if (error instanceof ApiError && error.status === 404) outcome.deleted.push(only.id);
      else throw error;
    }
    return outcome;
  }
  const { results } = await api.deleteStudies(
    studies.map((s) => s.id),
    stop,
  );
  for (const item of results) {
    if (item.outcome === "deleted" || item.outcome === "not_found") outcome.deleted.push(item.id);
    else if (item.outcome === "stopping") outcome.stopping.push(item.id);
    else if (item.outcome === "active") outcome.active.push(item.id);
    else outcome.failed.push(item.id);
  }
  return outcome;
}

/**
 * Confirm deleting one or more studies. Names them, says plainly what goes and what stays, and
 * offers "Stop and delete" when one is still working (the server decides; a study that started
 * working after the list loaded turns the button into "Stop and delete" instead of failing).
 */
export function DeleteStudiesDialog({
  studies,
  open,
  onOpenChange,
  onDone,
}: {
  studies: DeletableStudy[];
  open: boolean;
  onOpenChange: (open: boolean) => void;
  /** Called with the ids that are gone or going, after the toast. */
  onDone: (removed: string[]) => void | Promise<void>;
}) {
  const client = useQueryClient();
  // Ids the server said are still working, on top of what the statuses already show.
  const [refused, setRefused] = useState<string[]>([]);
  const working = studies.filter((s) => WORKING_STATUSES.has(s.status) || refused.includes(s.id));
  const stop = working.length > 0;
  const many = studies.length > 1;

  const run = useMutation({
    mutationFn: () => remove(studies, stop),
    onSuccess: async (outcome) => {
      const removed = [...outcome.deleted, ...outcome.stopping];
      const summary = deleteSummary(outcome);
      // A page still showing a deleted study must not ask for it again (a 404): stop its
      // requests, let the caller leave the page, and only then forget what was loaded.
      const forget = async () => {
        await Promise.all(removed.map((id) => client.cancelQueries({ queryKey: ["study", id] })));
        await onDone(removed);
        for (const id of removed) client.removeQueries({ queryKey: ["study", id] });
        await client.invalidateQueries({ queryKey: studiesQuery.queryKey });
      };
      if (outcome.active.length) {
        // Still working, and we had not asked to stop: ask again, now as "Stop and delete".
        setRefused(outcome.active);
        if (removed.length || outcome.failed.length) toast(summary.message, summary.tone);
        if (removed.length) await forget();
        return;
      }
      toast(summary.message, summary.tone);
      setRefused([]);
      await forget();
      onOpenChange(false);
    },
  });

  const close = (next: boolean) => {
    if (!next) {
      setRefused([]);
      run.reset();
    }
    onOpenChange(next);
  };

  return (
    <Dialog
      open={open}
      onOpenChange={close}
      busy={run.isPending}
      testId="delete-dialog"
      title={many ? `Delete ${studies.length} studies?` : "Delete this study?"}
      description="This can't be undone."
      footer={
        <>
          <Button variant="secondary" onClick={() => close(false)} disabled={run.isPending}>
            Cancel
          </Button>
          <Button
            variant="danger"
            onClick={() => run.mutate()}
            loading={run.isPending}
            data-testid="confirm-delete"
          >
            {stop ? "Stop and delete" : many ? `Delete ${studies.length} studies` : "Delete study"}
          </Button>
        </>
      }
    >
      <ul className="grid gap-1 rounded-md border border-line bg-raised px-3 py-2 text-sm">
        {studies.slice(0, SHOWN).map((study) => (
          <li key={study.id} className="truncate font-medium text-ink" data-user-text>
            {study.title}
          </li>
        ))}
        {studies.length > SHOWN ? (
          <li className="text-muted">and {studies.length - SHOWN} more</li>
        ) : null}
      </ul>
      {stop ? (
        <Callout tone="warning" title={many ? `${working.length} still working` : "Still working"}>
          {many && working.length < studies.length
            ? "Their runs are stopped first, then they are deleted."
            : many
              ? "Their runs are stopped first, then the studies are deleted."
              : "Its runs are stopped first, then the study is deleted."}
        </Callout>
      ) : null}
      <div className="grid gap-2 text-sm text-ink-soft">
        <p>
          <span className="font-medium text-ink">Removed:</span> the{" "}
          {many ? "studies and everything in them" : "study and everything in it"}: the code we
          wrote, every run and its files, the results and report, your questions, and any share
          link, which stops working at once. The paper goes too, unless another study uses it.
        </p>
        <p>
          <span className="font-medium text-ink">Kept:</span> what {many ? "they have" : "it has"}{" "}
          already cost stays counted against your daily limits.
        </p>
      </div>
      {run.error ? <ErrorNote message={run.error.message} /> : null}
    </Dialog>
  );
}
