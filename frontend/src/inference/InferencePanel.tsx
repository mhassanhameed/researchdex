import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  api,
  inferencePreviewQuery,
  inferencesQuery,
  revisionDiffQuery,
  type InferencePreview,
} from "@/api/client";
import { ErrorNote } from "@/components/ErrorNote";
import { Button } from "@/components/ui/button";
import { InferenceView, RevisionDiffView } from "./InferenceView";

type Role = "calibration" | "validation" | "both" | "display";
const ROLES: Role[] = ["calibration", "validation", "both", "display"];

function DiffLoader({ studyId, number }: { studyId: string; number: number }) {
  const query = useQuery(revisionDiffQuery(studyId, number));
  if (query.error) return <ErrorNote message={query.error.message} />;
  return query.data ? <RevisionDiffView diff={query.data} /> : null;
}

function Start({ studyId, preview: initial }: { studyId: string; preview: InferencePreview }) {
  const client = useQueryClient();
  const [roles, setRoles] = useState<Record<string, Role>>({});
  const changed = Object.keys(roles).length > 0;
  // Security L-2: with changed roles, what can start and what it costs come from a preview with
  // those roles, so the approved amount is the one the start checks.
  const chosen = useQuery({ ...inferencePreviewQuery(studyId, roles), enabled: changed });
  const preview = changed ? chosen.data : initial;
  const start = useMutation({
    mutationFn: (confirm: boolean) =>
      api.startInference(studyId, {
        roles: confirm
          ? Object.fromEntries(
              initial.roles.map((r) => [r.target_id, roles[r.target_id] ?? (r.role as Role)]),
            )
          : null,
        approve_additional_usd:
          preview && Number(preview.estimate_usd) > 0 ? preview.estimate_usd : null,
      }),
    onSuccess: () => void client.invalidateQueries({ queryKey: ["study", studyId] }),
  });
  return (
    <section className="grid gap-3 rounded-lg border border-line p-4" data-testid="infer-start">
      <h3 className="text-base font-semibold">Infer missing details</h3>
      {!initial.can_start ? (
        <p className="text-sm">Not possible: {initial.reason}</p>
      ) : (
        <>
          <p className="text-sm">
            The unstated values below are inferred from the calibration targets only, checked, and
            then validated on the held-out targets. Nothing is labelled INFERRED unless validation
            improves.
          </p>
          <ul className="grid gap-1 text-sm">
            {initial.unknowns.map((u) => (
              <li key={u.path}>
                <span className="font-mono break-all">{u.path}</span> (ran with{" "}
                {String(u.ledger_value ?? "no value")})
              </li>
            ))}
          </ul>
          <fieldset className="grid gap-2">
            <legend className="text-sm font-medium">Roles (you may change them)</legend>
            {initial.roles.map((r) => (
              <label key={r.target_id} className="grid gap-1 text-sm sm:grid-cols-[1fr_12rem]">
                <span>
                  {r.description} <span className="text-xs text-muted">({r.reason})</span>
                </span>
                <select
                  className="min-h-11 rounded-md border border-line bg-surface px-2"
                  value={roles[r.target_id] ?? r.role}
                  onChange={(e) =>
                    setRoles({ ...roles, [r.target_id]: e.currentTarget.value as Role })
                  }
                >
                  {ROLES.map((role) => (
                    <option key={role} value={role}>
                      {role}
                    </option>
                  ))}
                </select>
              </label>
            ))}
          </fieldset>
          {chosen.error ? <ErrorNote message={chosen.error.message} /> : null}
          {changed ? (
            <Button variant="quiet" onClick={() => setRoles({})}>
              Back to the proposed roles
            </Button>
          ) : null}
          {preview && !preview.can_start ? (
            <p className="text-sm" data-testid="infer-not-possible">
              Not possible with these roles: {preview.reason}
            </p>
          ) : null}
          <p className="text-sm text-muted" data-testid="infer-estimate">
            {preview
              ? `About ${preview.simulations} simulations. Estimated cost $${Number(
                  preview.estimate_usd,
                ).toFixed(2)} (${preview.estimate_basis}${changed ? ", with your roles" : ""}).`
              : chosen.error
                ? "Could not price your roles."
                : "Pricing your roles…"}
          </p>
          <div className="flex flex-wrap gap-3">
            <Button
              onClick={() => start.mutate(true)}
              disabled={start.isPending || !preview || !preview.can_start}
            >
              {changed ? "Start with my roles" : "Confirm roles and start"}
            </Button>
          </div>
        </>
      )}
      {start.error ? <ErrorNote message={start.error.message} /> : null}
    </section>
  );
}

export function InferencePanel({ studyId, canStart }: { studyId: string; canStart: boolean }) {
  const list = useQuery({ ...inferencesQuery(studyId), refetchInterval: canStart ? false : 5000 });
  const preview = useQuery({ ...inferencePreviewQuery(studyId), enabled: canStart });
  const [shown, setShown] = useState<number | null>(null);
  if (list.error) return <ErrorNote message={list.error.message} />;
  return (
    <section className="grid gap-4" aria-label="Inference">
      <h2 className="text-lg font-semibold">Inference of missing details</h2>
      {canStart && preview.data ? <Start studyId={studyId} preview={preview.data} /> : null}
      {preview.error ? <ErrorNote message={preview.error.message} /> : null}
      {(list.data ?? []).map((inference) => (
        <InferenceView
          key={inference.id}
          inference={inference}
          revisionLink={(n) => (
            <div className="grid gap-2">
              <Button variant="quiet" onClick={() => setShown(shown === n ? null : n)}>
                {shown === n ? "Hide" : "Show"} what changed in Revision {n}
              </Button>
              {shown === n ? <DiffLoader studyId={studyId} number={n} /> : null}
            </div>
          )}
        />
      ))}
      {list.data && list.data.length === 0 && !canStart ? (
        <p className="text-sm text-muted">No inference yet.</p>
      ) : null}
    </section>
  );
}
