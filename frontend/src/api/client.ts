import { queryOptions } from "@tanstack/react-query";
import { fieldErrorsFrom, type FieldErrors } from "./fieldErrors";
import type { components } from "./schema";
import { DEMO, DemoResponseError, demoPdfUrl, demoRequest } from "@/demo/demo";

export type AuthState = components["schemas"]["AuthState"];
export type Study = components["schemas"]["StudyOut"];
export type StudyList = components["schemas"]["StudyList"];
export type Understanding = components["schemas"]["StudyUnderstanding"];
export type Parameter = components["schemas"]["ParameterOut"];
export type Target = components["schemas"]["TargetOut"];
export type NewTarget = components["schemas"]["AddTargetRequest"];
export type Evidence = components["schemas"]["EvidenceOut"];
export type DigitisedFigure = components["schemas"]["FigureOut"];
export type SpecItem = components["schemas"]["SpecItem"];
export type Execution = components["schemas"]["ExecutionOut"];
export type Plan = components["schemas"]["PlanOut"];
export type PlanEntry = components["schemas"]["PlanEntry"];
export type Run = components["schemas"]["RunOut"];
export type RunDetail = components["schemas"]["RunDetailOut"];
export type MetricSeries = components["schemas"]["MetricSeriesOut"];
export type ImplementationChoice = components["schemas"]["ImplementationChoiceOut"];
export type Override = string | number | boolean;
export type Report = components["schemas"]["ReportOut"];
export type Comparison = components["schemas"]["ComparisonOut"];
export type VerdictView = components["schemas"]["VerdictOut"];
export type Hypothesis = components["schemas"]["HypothesisOut"];
export type RevisionSummary = components["schemas"]["RevisionSummary"];
export type ShareLink = components["schemas"]["ShareLinkOut"];
export type InferenceStudy = components["schemas"]["InferenceStudyOut"];
export type InferencePreview = components["schemas"]["InferencePreviewOut"];
export type InferenceStart = components["schemas"]["InferenceStartRequest"];
export type PosteriorParameter = components["schemas"]["PosteriorParameterOut"];
export type ValidationChange = components["schemas"]["ValidationChangeOut"];
export type RevisionDiff = components["schemas"]["RevisionDiffOut"];
export type OpsSummary = components["schemas"]["OpsSummaryOut"];
export type Lab = components["schemas"]["LabOut"];
export type LabParameter = components["schemas"]["LabParameterOut"];
export type LabRun = components["schemas"]["LabRunOut"];
export type ComputePause = components["schemas"]["ComputePauseOut"];
export type ImplementationView = components["schemas"]["ImplementationViewOut"];
export type Implementation = components["schemas"]["ImplementationOut"];
export type Usage = components["schemas"]["UsageOut"];
export type PaperOverview = components["schemas"]["PaperOverviewOut"];
export type CheckedClaim = components["schemas"]["CheckedClaim"];
export type Question = components["schemas"]["QuestionOut"];
export type AuthProviders = components["schemas"]["AuthProviders"];
export type StudyDelete = components["schemas"]["StudyDeleteOut"];
export type BulkDelete = components["schemas"]["BulkDeleteOut"];
export type BulkDeleteItem = components["schemas"]["BulkDeleteItem"];
export type Invite = components["schemas"]["InviteOut"];
export type InviteCreated = components["schemas"]["InviteCreatedOut"];
export type InviteList = components["schemas"]["InviteList"];

const BASE = "/api/v1";

/** Checked against `backend/app/contracts/auth.py` by fieldErrors.test.ts. */
export const MIN_PASSWORD_LENGTH = 12;

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
    readonly fields: FieldErrors = {},
    /** The API's error code ("study_active", "quota_exceeded", ...), when it sent one. */
    readonly code: string | null = null,
  ) {
    super(message);
  }
}

export function fieldError(error: unknown, field: string): string | undefined {
  return error instanceof ApiError ? error.fields[field] : undefined;
}

/** The message for the whole form, or null when every problem is shown under a field. */
export function formError(error: unknown, formFields: readonly string[]): string | null {
  if (!(error instanceof Error)) return null;
  return formFields.some((field) => fieldError(error, field)) ? null : error.message;
}

let csrfToken: string | null = null;

export function rememberCsrf(token: string | null): void {
  csrfToken = token;
}

async function errorFrom(response: Response): Promise<ApiError> {
  const fallback = `Request failed (${response.status})`;
  try {
    const body = (await response.json()) as {
      error?: { message?: string; details?: unknown; code?: string };
    };
    return new ApiError(
      response.status,
      body.error?.message ?? fallback,
      fieldErrorsFrom(body.error?.details),
      body.error?.code ?? null,
    );
  } catch {
    return new ApiError(response.status, fallback);
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  if (DEMO) {
    try {
      return await demoRequest<T>(path, init);
    } catch (error) {
      if (error instanceof DemoResponseError) {
        throw new ApiError(error.status, error.message, fieldErrorsFrom(error.details));
      }
      throw error;
    }
  }
  const headers = new Headers(init.headers);
  if (init.method && init.method !== "GET" && csrfToken) headers.set("X-CSRF-Token", csrfToken);
  const response = await fetch(`${BASE}${path}`, { ...init, headers, credentials: "same-origin" });
  if (!response.ok) throw await errorFrom(response);
  return (response.status === 204 ? undefined : await response.json()) as T;
}

function postJson<T>(path: string, body: unknown): Promise<T> {
  return request<T>(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

async function adoptAuth(pending: Promise<AuthState>): Promise<AuthState> {
  const state = await pending;
  rememberCsrf(state.csrf_token);
  return state;
}

export const api = {
  me: () => adoptAuth(request<AuthState>("/auth/me")),
  providers: () => request<AuthProviders>("/auth/providers"),
  login: (email: string, password: string) =>
    adoptAuth(postJson<AuthState>("/auth/login", { email, password })),
  register: (inviteCode: string, email: string, password: string) =>
    adoptAuth(postJson<AuthState>("/auth/register", { invite_code: inviteCode, email, password })),
  logout: async () => {
    await request<undefined>("/auth/logout", { method: "POST" });
    rememberCsrf(null);
  },
  studies: () => request<StudyList>("/studies"),
  /** Delete one Study. A Study that is still working is refused (`study_active`) without `stop`. */
  deleteStudy: (id: string, stop: boolean) =>
    request<StudyDelete>(`/studies/${encodeURIComponent(id)}${stop ? "?stop=true" : ""}`, {
      method: "DELETE",
    }),
  deleteStudies: (ids: string[], stop: boolean) =>
    postJson<BulkDelete>("/studies/delete", { ids, stop }),
  invites: () => request<InviteList>("/ops/invites"),
  createInvite: (days: number) => postJson<InviteCreated>("/ops/invites", { days }),
  revokeInvite: (id: string) =>
    request<undefined>(`/ops/invites/${encodeURIComponent(id)}`, { method: "DELETE" }),
  study: (id: string) => request<Study>(`/studies/${encodeURIComponent(id)}`),
  understanding: (id: string) =>
    request<Understanding>(`/studies/${encodeURIComponent(id)}/understanding`),
  confirmTargets: (id: string, targetIds: string[]) =>
    postJson<Study>(`/studies/${encodeURIComponent(id)}/targets/confirm`, {
      target_ids: targetIds,
    }),
  addTarget: (id: string, target: NewTarget) =>
    postJson<Target>(`/studies/${encodeURIComponent(id)}/targets`, target),
  /** Same request as `uploadStudy`, through XHR so the page can show upload progress (0..1). */
  uploadStudyWithProgress: (file: File, title: string, onProgress: (fraction: number) => void) => {
    if (DEMO) return api.uploadStudy(file, title);
    const form = new FormData();
    form.append("file", file);
    if (title) form.append("title", title);
    return new Promise<Study>((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      xhr.open("POST", `${BASE}/studies/upload`);
      xhr.withCredentials = true;
      if (csrfToken) xhr.setRequestHeader("X-CSRF-Token", csrfToken);
      xhr.upload.onprogress = (event) => {
        if (event.lengthComputable) onProgress(event.loaded / event.total);
      };
      xhr.onload = () => {
        const response = new Response(xhr.responseText, { status: xhr.status });
        if (xhr.status >= 200 && xhr.status < 300) resolve(response.json() as Promise<Study>);
        else void errorFrom(response).then(reject);
      };
      xhr.onerror = () =>
        reject(new ApiError(0, "The upload was interrupted. Check your connection and try again."));
      xhr.send(form);
    });
  },
  uploadStudy: (file: File, title: string) => {
    const form = new FormData();
    form.append("file", file);
    if (title) form.append("title", title);
    return request<Study>("/studies/upload", { method: "POST", body: form });
  },
  execution: (id: string) => request<Execution>(`/studies/${encodeURIComponent(id)}/execution`),
  approvePlan: (id: string, overrides: Record<string, Override>) =>
    postJson<Plan>(`/studies/${encodeURIComponent(id)}/plan/approve`, { overrides }),
  denyPlan: (id: string) => postJson<Plan>(`/studies/${encodeURIComponent(id)}/plan/deny`, {}),
  run: (id: string, runId: string) =>
    request<RunDetail>(`/studies/${encodeURIComponent(id)}/runs/${encodeURIComponent(runId)}`),
  rerun: (id: string, runId: string) =>
    postJson<Run>(`/studies/${encodeURIComponent(id)}/runs/${encodeURIComponent(runId)}/rerun`, {}),
  report: (id: string) => request<Report>(`/studies/${encodeURIComponent(id)}/report`),
  shareReport: (id: string) =>
    postJson<ShareLink>(`/studies/${encodeURIComponent(id)}/report/share`, {}),
  revokeShare: (id: string) =>
    request<undefined>(`/studies/${encodeURIComponent(id)}/report/share`, { method: "DELETE" }),
  sharedReport: (token: string) => request<Comparison>(`/shared/${encodeURIComponent(token)}`),
  inferences: (id: string) =>
    request<InferenceStudy[]>(`/studies/${encodeURIComponent(id)}/inference`),
  // Security L-2: the preview is priced with the roles the person chose ("target_id:role").
  inferencePreview: (id: string, roles: Record<string, string> = {}) => {
    const query = new URLSearchParams(
      Object.entries(roles).map(([target, role]) => ["role", `${target}:${role}`]),
    ).toString();
    return request<InferencePreview>(
      `/studies/${encodeURIComponent(id)}/inference/preview${query ? `?${query}` : ""}`,
    );
  },
  startInference: (id: string, body: InferenceStart) =>
    postJson<InferenceStudy>(`/studies/${encodeURIComponent(id)}/inference`, body),
  revisionDiff: (id: string, number: number) =>
    request<RevisionDiff>(`/studies/${encodeURIComponent(id)}/revisions/${number}/diff`),
  lab: (id: string) => request<Lab>(`/studies/${encodeURIComponent(id)}/lab`),
  startLabRun: (id: string, experiment: string, values: Record<string, number | string>) =>
    postJson<Lab>(`/studies/${encodeURIComponent(id)}/lab/runs`, { experiment, values }),
  opsSummary: () => request<OpsSummary>("/ops/summary"),
  setComputePause: (paused: boolean, reason: string) =>
    request<ComputePause>("/ops/compute-pause", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ paused, reason }),
    }),
  implementation: (id: string) =>
    request<ImplementationView>(`/studies/${encodeURIComponent(id)}/implementation`),
  implementationFile: async (id: string, implementationId: string, name: string) => {
    const path = `/studies/${encodeURIComponent(id)}/implementation/${encodeURIComponent(implementationId)}/files/${encodeURIComponent(name)}`;
    if (DEMO) return demoRequest<string>(path);
    const response = await fetch(`${BASE}${path}`, { credentials: "same-origin" });
    if (!response.ok) throw await errorFrom(response);
    return response.text();
  },
  usage: (id: string) => request<Usage>(`/studies/${encodeURIComponent(id)}/usage`),
  overview: (id: string) => request<PaperOverview>(`/studies/${encodeURIComponent(id)}/overview`),
  requestOverview: (id: string) =>
    postJson<PaperOverview>(`/studies/${encodeURIComponent(id)}/overview`, {}),
  questions: (id: string) => request<Question[]>(`/studies/${encodeURIComponent(id)}/questions`),
  question: (id: string, questionId: string) =>
    request<Question>(
      `/studies/${encodeURIComponent(id)}/questions/${encodeURIComponent(questionId)}`,
    ),
  ask: (id: string, question: string) =>
    postJson<Question>(`/studies/${encodeURIComponent(id)}/questions`, { question }),
  importArxiv: (arxivId: string, title: string) =>
    postJson<Study>("/studies/arxiv", { arxiv_id: arxivId, title: title || null }),
};

export const meQuery = queryOptions({ queryKey: ["me"], queryFn: api.me, retry: false });
/** Statuses in which the system is working on its own (the list polls while any study is). */
export const WORKING_STATUSES: ReadonlySet<string> = new Set([
  "CREATED",
  "INGESTING",
  "EXTRACTING",
  "PLANNING",
  "GENERATING",
  "EXECUTING",
  "COMPARING",
  "DIAGNOSING",
  "INFERRING",
  "REVISING",
]);
export const studiesQuery = queryOptions({
  queryKey: ["studies"],
  queryFn: api.studies,
  // Live status without a refresh: poll while a study is working, slowly otherwise.
  refetchInterval: (query) =>
    DEMO
      ? false
      : query.state.data?.studies.some((s) => WORKING_STATUSES.has(s.status))
        ? 3_000
        : 30_000,
});
export const invitesQuery = queryOptions({ queryKey: ["ops", "invites"], queryFn: api.invites });
export const studyQuery = (id: string) =>
  queryOptions({ queryKey: ["study", id], queryFn: () => api.study(id) });
export const understandingQuery = (id: string) =>
  queryOptions({
    queryKey: ["study", id, "understanding"],
    queryFn: () => api.understanding(id),
  });
export const studyPdfUrl = (id: string) =>
  DEMO ? demoPdfUrl(id) : `${BASE}/studies/${encodeURIComponent(id)}/pdf`;
export const executionQuery = (id: string) =>
  queryOptions({ queryKey: ["study", id, "execution"], queryFn: () => api.execution(id) });
export const runQuery = (id: string, runId: string) =>
  queryOptions({ queryKey: ["study", id, "run", runId], queryFn: () => api.run(id, runId) });
export const reportQuery = (id: string) =>
  queryOptions({ queryKey: ["study", id, "report"], queryFn: () => api.report(id) });
export const sharedReportQuery = (token: string) =>
  queryOptions({
    queryKey: ["shared", token],
    queryFn: () => api.sharedReport(token),
    retry: false,
  });
export const inferencesQuery = (id: string) =>
  queryOptions({ queryKey: ["study", id, "inference"], queryFn: () => api.inferences(id) });
export const inferencePreviewQuery = (id: string, roles: Record<string, string> = {}) =>
  queryOptions({
    queryKey: ["study", id, "inference", "preview", roles],
    queryFn: () => api.inferencePreview(id, roles),
  });
export const revisionDiffQuery = (id: string, number: number) =>
  queryOptions({
    queryKey: ["study", id, "revision", number, "diff"],
    queryFn: () => api.revisionDiff(id, number),
  });
export const opsSummaryQuery = queryOptions({
  queryKey: ["ops"],
  queryFn: api.opsSummary,
  refetchInterval: 15_000,
});
export const labQuery = (id: string) =>
  queryOptions({
    queryKey: ["study", id, "lab"],
    queryFn: () => api.lab(id),
    // Poll only while a Lab run is open.
    refetchInterval: (query) =>
      query.state.data?.runs.some((r) => ["PLANNED", "QUEUED", "RUNNING"].includes(r.run.status))
        ? 3_000
        : false,
  });
export const implementationQuery = (id: string) =>
  queryOptions({
    queryKey: ["study", id, "implementation"],
    queryFn: () => api.implementation(id),
  });
export const implementationFileQuery = (id: string, implementationId: string, name: string) =>
  queryOptions({
    queryKey: ["implementation-file", implementationId, name],
    queryFn: () => api.implementationFile(id, implementationId, name),
    staleTime: Infinity, // a stored bundle never changes
  });
export const usageQuery = (id: string) =>
  queryOptions({ queryKey: ["study", id, "usage"], queryFn: () => api.usage(id) });
export const overviewQuery = (id: string) =>
  queryOptions({
    queryKey: ["study", id, "overview"],
    queryFn: () => api.overview(id),
    // The worker writes it a few seconds after extraction: poll only while it is pending.
    refetchInterval: (query) => (query.state.data?.status === "pending" ? 3_000 : false),
  });
export const questionsQuery = (id: string) =>
  queryOptions({
    queryKey: ["study", id, "questions"],
    queryFn: () => api.questions(id),
    refetchInterval: (query) =>
      query.state.data?.some((q) => q.status === "pending") ? 1_500 : false,
  });
export const providersQuery = queryOptions({
  queryKey: ["auth-providers"],
  queryFn: api.providers,
  staleTime: Infinity,
  retry: false,
});

/** The server-side Google sign-in (ADR 0017): a full-page navigation, never a fetch. */
export function googleStartUrl(
  mode: "login" | "register",
  options: { invite?: string; next?: string } = {},
) {
  const query = new URLSearchParams({ mode });
  if (options.invite) query.set("invite", options.invite);
  if (options.next) query.set("next", options.next);
  return `/api/auth/google/start?${query.toString()}`;
}
