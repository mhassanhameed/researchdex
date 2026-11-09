import { queryOptions } from "@tanstack/react-query";
import type { components } from "./schema";

export type AuthState = components["schemas"]["AuthState"];
export type Study = components["schemas"]["StudyOut"];
export type StudyList = components["schemas"]["StudyList"];

const BASE = "/api/v1";

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

let csrfToken: string | null = null;

export function rememberCsrf(token: string | null): void {
  csrfToken = token;
}

async function errorMessage(response: Response): Promise<string> {
  try {
    const body = (await response.json()) as { error?: { message?: string } };
    return body.error?.message ?? `Request failed (${response.status})`;
  } catch {
    return `Request failed (${response.status})`;
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.method && init.method !== "GET" && csrfToken) headers.set("X-CSRF-Token", csrfToken);
  const response = await fetch(`${BASE}${path}`, { ...init, headers, credentials: "same-origin" });
  if (!response.ok) throw new ApiError(response.status, await errorMessage(response));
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
  login: (email: string, password: string) =>
    adoptAuth(postJson<AuthState>("/auth/login", { email, password })),
  register: (inviteCode: string, email: string, password: string) =>
    adoptAuth(postJson<AuthState>("/auth/register", { invite_code: inviteCode, email, password })),
  logout: async () => {
    await request<undefined>("/auth/logout", { method: "POST" });
    rememberCsrf(null);
  },
  studies: () => request<StudyList>("/studies"),
  study: (id: string) => request<Study>(`/studies/${encodeURIComponent(id)}`),
  uploadStudy: (file: File, title: string) => {
    const form = new FormData();
    form.append("file", file);
    if (title) form.append("title", title);
    return request<Study>("/studies/upload", { method: "POST", body: form });
  },
  importArxiv: (arxivId: string, title: string) =>
    postJson<Study>("/studies/arxiv", { arxiv_id: arxivId, title: title || null }),
};

export const meQuery = queryOptions({ queryKey: ["me"], queryFn: api.me, retry: false });
export const studiesQuery = queryOptions({ queryKey: ["studies"], queryFn: api.studies });
export const studyQuery = (id: string) =>
  queryOptions({ queryKey: ["study", id], queryFn: () => api.study(id) });
