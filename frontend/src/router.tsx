import { QueryClient } from "@tanstack/react-query";
import {
  createRootRouteWithContext,
  createRoute,
  createRouter,
  lazyRouteComponent,
  Link,
  Navigate,
  Outlet,
  redirect,
} from "@tanstack/react-router";
import type { ReactNode } from "react";
import { RunScreen } from "@/execution/RunScreen";
import { Logo } from "@/components/Logo";
import { LostThreadArt } from "@/components/illustrations";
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
import { LandingScreen } from "@/landing/LandingScreen";
import { StudyScreen } from "@/study/StudyScreen";
import { parseStudySearch } from "@/study/tabs";
import { SharedReportScreen } from "@/report/SharedReportScreen";

export const queryClient = new QueryClient({
  defaultOptions: { queries: { retry: 1, staleTime: 5_000 } },
});

function StandalonePage({ children }: { children: ReactNode }) {
  return (
    <div className="grid min-h-dvh grid-rows-[auto_1fr]">
      <header className="glass sticky top-0 z-30 border-b border-line">
        <div className="mx-auto flex h-14 max-w-6xl items-center px-4 sm:px-6">
          <Link to="/" className="inline-flex min-h-11 items-center">
            <Logo />
          </Link>
        </div>
      </header>
      <main id="main" className="relative grid place-items-center overflow-hidden px-4 py-16">
        <div
          aria-hidden
          className="absolute inset-0 bg-graticule [mask-image:radial-gradient(closest-side,black,transparent)]"
        />
        {children}
      </main>
    </div>
  );
}

export function NotFound() {
  return (
    <StandalonePage>
      <div className="relative grid max-w-md justify-items-center gap-3 text-center">
        <LostThreadArt className="mb-2 h-28 w-44" />
        <p className="readout">404</p>
        <h1 className="font-display text-4xl text-ink">Page not found</h1>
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

/**
 * "/" is the public front page for a visitor who is not logged in, and the studies list for
 * one who is (flagship redesign). Old links to "/" keep working either way.
 */
const home = createRoute({
  getParentRoute: () => root,
  path: "/",
  beforeLoad: async ({ context }) => {
    try {
      await context.queryClient.ensureQueryData(meQuery);
      return { signedIn: true };
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) return { signedIn: false };
      throw error;
    }
  },
  loader: ({ context }) =>
    context.signedIn ? context.queryClient.ensureQueryData(studiesQuery) : null,
  component: Home,
});

function Home() {
  const { signedIn } = home.useRouteContext();
  return signedIn ? (
    <Shell>
      <StudyListScreen />
    </Shell>
  ) : (
    <LandingScreen />
  );
}

/** The front page for anyone, logged in or not (to show or share it). */
const welcome = createRoute({
  getParentRoute: () => root,
  path: "/welcome",
  component: LandingScreen,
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

// Development only: design explorations and the component gallery. `import.meta.env.DEV` is
// false in a production build, so these routes and their modules are not in it.
const devRoutes = import.meta.env.DEV
  ? [
      createRoute({
        getParentRoute: () => root,
        path: "/_dev/directions",
        component: lazyRouteComponent(() => import("@/dev/Directions")),
      }),
      createRoute({
        getParentRoute: () => root,
        path: "/_dev/components",
        component: lazyRouteComponent(() => import("@/dev/Components")),
      }),
    ]
  : [];

const routeTree = root.addChildren([
  ...devRoutes,
  home,
  welcome,
  evaluation,
  login,
  register,
  shared,
  app.addChildren([newStudy, study, evidence, run, opsPage]),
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
