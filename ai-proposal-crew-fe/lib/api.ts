import { getAccessToken } from "./auth";
import { AuthResponse, Proposal, ProposalInput, ProposalStats, ProposalSummary, User } from "./types";

const API_BASE = "/api/backend/v1";
const REQUEST_TIMEOUT_MS = 20_000;
export const PAGE_SIZE = 20;

export class ApiError extends Error {
  constructor(message: string, readonly status: number) {
    super(message);
    this.name = "ApiError";
  }
}

let unauthorizedHandler: (() => void) | null = null;

/** Called when the API answers 401 on an authenticated request (expired or revoked session). */
export function onUnauthorized(handler: (() => void) | null): void {
  unauthorizedHandler = handler;
}

type ValidationIssue = { loc?: unknown[]; msg?: string };

export function errorMessage(body: unknown, status: number): string {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string" && detail.trim()) return detail;
  if (Array.isArray(detail) && detail.length > 0) {
    return detail
      .map((issue: ValidationIssue) => {
        const field = Array.isArray(issue.loc) ? issue.loc.filter(part => part !== "body").join(".") : "";
        const message = (issue.msg ?? "Giá trị không hợp lệ").replace(/^Value error, /, "");
        return field ? `${field}: ${message}` : message;
      })
      .join("; ");
  }
  if (status === 429) return "Bạn thao tác quá nhanh. Vui lòng thử lại sau ít phút.";
  if (status >= 500) return "Máy chủ đang gặp sự cố. Vui lòng thử lại sau.";
  return `Lỗi API ${status}`;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const token = getAccessToken();
  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      ...init,
      headers: {
        "Content-Type": "application/json",
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
        ...init?.headers,
      },
      cache: "no-store",
      signal: init?.signal ?? AbortSignal.timeout(REQUEST_TIMEOUT_MS),
    });
  } catch {
    throw new ApiError("Không kết nối được backend.", 0);
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    if (response.status === 401 && token) unauthorizedHandler?.();
    throw new ApiError(errorMessage(body, response.status), response.status);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

/** True when the failure means the backend could not be reached at all. */
export function isOffline(error: unknown): boolean {
  return error instanceof ApiError ? error.status === 0 || error.status >= 502 : true;
}

export const authApi = {
  register: (payload: { full_name: string; email: string; password: string }) =>
    request<AuthResponse>("/auth/register", { method: "POST", body: JSON.stringify(payload) }),
  login: (payload: { email: string; password: string }) =>
    request<AuthResponse>("/auth/login", { method: "POST", body: JSON.stringify(payload) }),
  me: () => request<User>("/auth/me"),
  /** Ends every session of this account on the server. */
  logout: () => request<void>("/auth/logout", { method: "POST" }),
};

export const proposalApi = {
  list: (offset = 0, limit = PAGE_SIZE) => request<ProposalSummary[]>(`/proposals?limit=${limit}&offset=${offset}`),
  stats: () => request<ProposalStats>("/proposals/stats"),
  get: (id: string) => request<Proposal>(`/proposals/${encodeURIComponent(id)}`),
  create: (payload: ProposalInput) =>
    request<Proposal>("/proposals", { method: "POST", body: JSON.stringify(payload) }),
  run: (id: string) => request<Proposal>(`/proposals/${encodeURIComponent(id)}/run`, { method: "POST" }),
};
