import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useId, useState } from "react";
import { api, invitesQuery, type Invite } from "@/api/client";
import { ErrorNote } from "@/components/ErrorNote";
import { Button } from "@/components/ui/button";
import { CopyButton } from "@/components/ui/copy-button";
import { inputClass } from "@/components/ui/field";
import { LoadingBlock } from "@/components/ui/skeleton";
import { toast } from "@/components/ui/toast";
import { fullDate, timeAgo } from "@/lib/time";

const EXPIRIES = [
  { days: 1, label: "1 day" },
  { days: 3, label: "3 days" },
  { days: 7, label: "7 days" },
  { days: 14, label: "14 days" },
  { days: 30, label: "30 days" },
];

function InviteRow({ invite }: { invite: Invite }) {
  const client = useQueryClient();
  const revoke = useMutation({
    mutationFn: () => api.revokeInvite(invite.id),
    onSuccess: async () => {
      toast("Invite revoked", "success");
      await client.invalidateQueries({ queryKey: invitesQuery.queryKey });
    },
  });
  return (
    <li className="grid gap-1 py-2.5 sm:grid-cols-[minmax(0,1fr)_auto] sm:items-center sm:gap-4">
      <div className="grid min-w-0 gap-0.5">
        <span className="font-mono text-sm text-ink">{invite.hint}…</span>
        <span className="text-sm text-muted">
          Expires <time dateTime={invite.expires_at}>{fullDate(invite.expires_at)}</time>
          {" · "}made {timeAgo(invite.created_at)}
          {invite.created_by ? (
            <>
              {" by "}
              <span className="break-all">{invite.created_by}</span>
            </>
          ) : (
            " from the command line"
          )}
        </span>
        {revoke.error ? <ErrorNote message={revoke.error.message} /> : null}
      </div>
      <Button
        variant="secondary"
        size="sm"
        className="justify-self-start text-danger"
        onClick={() => revoke.mutate()}
        loading={revoke.isPending}
        aria-label={`Revoke the invite starting ${invite.hint}`}
      >
        Revoke
      </Button>
    </li>
  );
}

/** Admins make, copy and revoke single-use invite codes (UI round 2). */
export function InvitesCard() {
  const client = useQueryClient();
  const selectId = useId();
  const [days, setDays] = useState(7);
  const invites = useQuery(invitesQuery);
  const create = useMutation({
    mutationFn: () => api.createInvite(days),
    onSuccess: () => client.invalidateQueries({ queryKey: invitesQuery.queryKey }),
  });
  const made = create.data;
  const link = made ? `${window.location.origin}/register#invite=${made.code}` : "";

  return (
    <section
      aria-labelledby="invites"
      className="grid gap-4 rounded-lg border border-line bg-surface p-4 shadow-xs"
      data-testid="invites-card"
    >
      <div className="grid gap-1">
        <h2 id="invites" className="text-lg font-semibold">
          Invites
        </h2>
        <p className="text-sm text-muted">
          A code lets one person create an account, once. Making and revoking codes is recorded in
          the audit log.
        </p>
      </div>

      <div className="flex flex-wrap items-end gap-3">
        <div className="grid gap-1.5">
          <label htmlFor={selectId} className="text-sm font-medium">
            Expires after
          </label>
          <select
            id={selectId}
            value={days}
            onChange={(event) => setDays(Number(event.target.value))}
            className={`${inputClass} w-36`}
          >
            {EXPIRIES.map((option) => (
              <option key={option.days} value={option.days}>
                {option.label}
              </option>
            ))}
          </select>
        </div>
        <Button onClick={() => create.mutate()} loading={create.isPending}>
          Create invite code
        </Button>
      </div>
      {create.error ? <ErrorNote message={create.error.message} /> : null}

      {made ? (
        <div
          className="grid gap-2 rounded-lg border border-success-line bg-success-bg p-3"
          data-testid="new-invite"
        >
          <p className="text-sm font-medium text-ink">
            New code, shown once. Copy it now: it can&apos;t be shown again.
          </p>
          <div className="flex flex-wrap items-center gap-2">
            <code
              className="min-w-0 rounded-md border border-line bg-surface px-2 py-1.5 font-mono text-sm break-all text-ink"
              data-testid="invite-code"
            >
              {made.code}
            </code>
            <CopyButton text={made.code} label="Copy code" />
            <CopyButton text={link} label="Copy sign-up link" />
          </div>
          <p className="text-sm text-ink-soft">
            Expires {fullDate(made.invite.expires_at)}. Send it privately: anyone with the code can
            use it.
          </p>
        </div>
      ) : null}

      <div className="grid gap-1">
        <h3 className="text-sm font-medium">Active codes</h3>
        {invites.isPending ? (
          <LoadingBlock label="Loading invites…" lines={2} />
        ) : invites.error ? (
          <ErrorNote message={invites.error.message} />
        ) : invites.data.invites.length === 0 ? (
          <p className="text-sm text-muted">None. Used and expired codes are not listed.</p>
        ) : (
          <ul className="divide-y divide-line border-y border-line" data-testid="invite-list">
            {invites.data.invites.map((invite) => (
              <InviteRow key={invite.id} invite={invite} />
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}
