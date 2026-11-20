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
import { RunScreen } from "@/execution/RunScreen";
import { EvidenceScreen } from "@/understanding/EvidenceScreen";
import { ApiError, meQuery, opsSummaryQuery, studiesQuery, studyQuery } from "@/api/client";
import { LoginScreen, RegisterScreen } from "@/screens/AuthScreens";
import { EvaluationScreen } from "@/screens/EvaluationScreen";
import { NewStudyScreen } from "@/screens/NewStudyScreen";
import { OpsScreen } from "@/screens/OpsScreen";
import { Shell } from "@/screens/Shell";
import { StudyListScreen } from "@/screens/StudyListScreen";
import { StudyScreen } from "@/screens/StudyScreen";
import { SharedReportScreen } from "@/report/ReportPanel";

export const queryClient = new QueryClient({
  defaultOptions: { queries: { retry: 1, staleTime: 5_000 } },
});

function NotFound() {
  return (
    <main className="mx-auto grid max-w-md gap-3 px-4 py-16">
      <h1 className="text-xl font-semibold">Not found</h1>
      <Link to="/" className="inline-block py-3 text-accent underline">
        Back to studies
      </Link>
    </main>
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
    <main className="mx-auto grid max-w-md gap-3 px-4 py-16">
      <h1 className="text-xl font-semibold">Something went wrong</h1>
      <p className="text-sm text-muted">
        {error instanceof Error ? error.message : "Please try again."}
      </p>
    </main>
  );
}

function Pending() {
  return <p className="p-6 text-sm text-muted">Loading…</p>;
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

// Stage 7: the evaluation results are public and read-only (no account needed).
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
