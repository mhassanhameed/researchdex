import { QueryClient } from "@tanstack/react-query";
import {
  createRootRouteWithContext,
  createRoute,
  createRouter,
  Link,
  Navigate,
  Outlet,
  redirect,
} from "@tanstack/react-router";
import type { ReactNode } from "react";
import { RunScreen } from "@/execution/RunScreen";
import { Logo } from "@/components/Logo";
import { Button } from "@/components/ui/button";
import { TechnicalDetails } from "@/components/ui/disclosure";
import { LoadingBlock } from "@/components/ui/skeleton";
import { EvidenceScreen } from "@/understanding/EvidenceScreen";
import { ApiError, meQuery, opsSummaryQuery, studiesQuery, studyQuery } from "@/api/client";
import { LoginScreen, RegisterScreen } from "@/screens/AuthScreens";
import { EvaluationScreen } from "@/screens/EvaluationScreen";
import { NewStudyScreen } from "@/screens/NewStudyScreen";
import { OpsScreen } from "@/screens/OpsScreen";
import { Shell } from "@/screens/Shell";
import { StudyListScreen } from "@/screens/StudyListScreen";
import { StudyScreen } from "@/study/StudyScreen";
import { parseStudySearch } from "@/study/tabs";
import { SharedReportScreen } from "@/report/SharedReportScreen";

export const queryClient = new QueryClient({
  defaultOptions: { queries: { retry: 1, staleTime: 5_000 } },
});

function StandalonePage({ children }: { children: ReactNode }) {
  return (
    <div className="grid min-h-dvh grid-rows-[auto_1fr]">
      <header className="border-b border-line bg-surface">
        <div className="mx-auto flex h-14 max-w-6xl items-center px-4 sm:px-6">
          <Link to="/" className="inline-flex min-h-11 items-center">
            <Logo />
          </Link>
        </div>
      </header>
      <main id="main" className="grid place-items-center px-4 py-16">
        {children}
      </main>
    </div>
  );
}

export function NotFound() {
  return (
    <StandalonePage>
      <div className="grid max-w-md justify-items-center gap-3 text-center">
        <p className="font-mono text-sm text-muted">404</p>
        <h1 className="text-2xl font-semibold tracking-tight">Page not found</h1>
        <p className="text-md text-muted">
          This page doesn&apos;t exist, or it belongs to another account.
        </p>
        <Button asChild className="mt-2">
          <Link to="/">Back to your studies</Link>
        </Button>
      </div>
    </StandalonePage>
  );
}

function RouteError({ error }: { error: unknown }) {
  if (error instanceof ApiError && (error.status === 404 || error.status === 403)) {
    return <NotFound />;
  }
  if (error instanceof ApiError && error.status === 401) {
    queryClient.removeQueries({ queryKey: meQuery.queryKey });
    return <Navigate to="/login" />;
  }
  return (
    <StandalonePage>
      <div className="grid w-full max-w-md gap-4">
        <h1 className="text-2xl font-semibold tracking-tight">Something went wrong</h1>
        <p className="text-md text-muted">
          The page couldn&apos;t load. Your data is safe; try again in a moment.
        </p>
        <TechnicalDetails>
          {error instanceof Error ? error.message : String(error)}
        </TechnicalDetails>
        <div className="flex flex-wrap gap-2">
          <Button onClick={() => window.location.reload()}>Try again</Button>
          <Button variant="secondary" asChild>
            <Link to="/">Back to your studies</Link>
          </Button>
        </div>
      </div>
    </StandalonePage>
  );
}

function Pending() {
  return (
    <div className="mx-auto grid max-w-6xl gap-4 px-4 py-8 sm:px-6">
      <LoadingBlock label="Loading…" lines={4} />
    </div>
  );
}

const root = createRootRouteWithContext<{ queryClient: QueryClient }>()({
  component: Outlet,
  notFoundComponent: NotFound,
  errorComponent: RouteError,
  pendingComponent: Pending,
});

const login = createRoute({ getParentRoute: () => root, path: "/login", component: LoginScreen });
const register = createRoute({
  getParentRoute: () => root,
  path: "/register",
  component: RegisterScreen,
});

const app = createRoute({
  getParentRoute: () => root,
  id: "app",
  component: Shell,
  beforeLoad: async ({ context }) => {
    try {
      await context.queryClient.ensureQueryData(meQuery);
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) throw redirect({ to: "/login" });
      throw error;
    }
  },
});

const studies = createRoute({
  getParentRoute: () => app,
  path: "/",
  component: StudyListScreen,
  loader: ({ context }) => context.queryClient.ensureQueryData(studiesQuery),
});
const newStudy = createRoute({
  getParentRoute: () => app,
  path: "/studies/new",
  component: NewStudyScreen,
});
const study = createRoute({
  getParentRoute: () => app,
  path: "/studies/$studyId",
  component: StudyScreen,
  validateSearch: parseStudySearch,
  loader: ({ context, params }) => context.queryClient.ensureQueryData(studyQuery(params.studyId)),
});

const evidence = createRoute({
  getParentRoute: () => app,
  path: "/studies/$studyId/evidence/$evidenceId",
  component: EvidenceScreen,
});

const run = createRoute({
  getParentRoute: () => app,
  path: "/studies/$studyId/runs/$runId",
  component: RunScreen,
});

const opsPage = createRoute({
  getParentRoute: () => app,
  path: "/ops",
  component: OpsScreen,
  loader: ({ context }) => context.queryClient.ensureQueryData(opsSummaryQuery),
});

const shared = createRoute({
  getParentRoute: () => root,
  path: "/r/$token",
  component: SharedReportScreen,
});

// The evaluation results are public and read-only (no account needed).
const evaluation = createRoute({
  getParentRoute: () => root,
  path: "/evaluation",
  component: EvaluationScreen,
});

const routeTree = root.addChildren([
  evaluation,
  login,
  register,
  shared,
  app.addChildren([studies, newStudy, study, evidence, run, opsPage]),
]);

export const router = createRouter({
  routeTree,
  context: { queryClient },
  defaultPendingComponent: Pending,
});

declare module "@tanstack/react-router" {
  interface Register {
    router: typeof router;
  }
}
