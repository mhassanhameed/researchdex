import { useMutation, useQueryClient, useSuspenseQuery } from "@tanstack/react-query";
import { Link, Outlet, useNavigate } from "@tanstack/react-router";
import { api, meQuery } from "@/api/client";
import { Button } from "@/components/ui/button";
import { DEMO } from "@/demo/demo";
import { DemoBanner } from "@/demo/DemoBanner";

export function Shell() {
  const { data } = useSuspenseQuery(meQuery);
  const client = useQueryClient();
  const navigate = useNavigate();
  const logout = useMutation({
    mutationFn: api.logout,
    onSuccess: async () => {
      client.clear();
      await navigate({ to: "/login" });
    },
  });

  return (
    <div className="min-h-dvh">
      <DemoBanner />
      <header className="border-b border-line bg-surface">
        <div className="mx-auto flex max-w-3xl items-center justify-between gap-3 px-4 py-2">
          <Link to="/" className="inline-flex min-h-11 items-center font-mono text-sm text-accent">
            ResearchDex
          </Link>
          <div className="flex min-w-0 items-center gap-3">
            {data.user.role === "admin" ? (
              <Link to="/ops" className="inline-flex min-h-11 items-center text-sm text-accent">
                Ops
              </Link>
            ) : null}
            <span className="hidden truncate text-sm text-muted sm:inline">{data.user.email}</span>
            {DEMO ? null : (
              <Button variant="quiet" onClick={() => logout.mutate()} disabled={logout.isPending}>
                Log out
              </Button>
            )}
          </div>
        </div>
      </header>
      <main className="mx-auto max-w-3xl px-4 py-6 sm:py-10">
        <Outlet />
      </main>
    </div>
  );
}
