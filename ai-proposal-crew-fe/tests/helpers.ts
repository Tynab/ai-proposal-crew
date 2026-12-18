import { vi } from "vitest";
import { Proposal } from "@/lib/types";

export function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

export function mockFetch(...responses: (Response | Error)[]) {
  const fetchMock = vi.fn();
  for (const response of responses) {
    if (response instanceof Error) fetchMock.mockRejectedValueOnce(response);
    else fetchMock.mockResolvedValueOnce(response);
  }
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

export const user = { id: "u1", email: "an@example.com", full_name: "Nguyễn Minh Anh", created_at: "2026-12-18T00:00:00Z" };

export function proposal(overrides: Partial<Proposal> = {}): Proposal {
  return {
    id: "p1",
    title: "Đề xuất CRM",
    client_name: "Acme Retail",
    company_name: "Nova Consulting",
    client_brief: "Acme needs a unified CRM implementation for sales and support teams.",
    service_description: "Discovery, design, implementation and support.",
    budget: "",
    timeline: "",
    constraints: "",
    language: "Tiếng Việt",
    status: "completed",
    current_stage: "Proposal đã sẵn sàng",
    current_step: 4,
    requirements_analysis: { executive_need: "CRM" },
    solution_plan: null,
    risk_review: null,
    final_markdown: "# Proposal\n\nNội dung",
    error_message: null,
    created_at: "2026-12-18T00:00:00Z",
    updated_at: "2026-12-18T00:00:00Z",
    ...overrides,
  };
}
