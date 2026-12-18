import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import Home from "@/app/page";
import { getAccessToken, saveAccessToken } from "@/lib/auth";
import { loadDraft } from "@/lib/draft";
import { ProposalSummary } from "@/lib/types";
import { jsonResponse, proposal, user } from "./helpers";

type Handler = (init: RequestInit | undefined) => Response | Promise<Response>;

/** Answers fetch calls by "METHOD path" (query string ignored unless the key has one). */
function routeFetch(routes: Record<string, Handler>) {
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    const path = url.replace("/api/backend/v1", "");
    const method = init?.method ?? "GET";
    const handler = routes[`${method} ${path}`] ?? routes[`${method} ${path.split("?")[0]}`];
    if (!handler) throw new Error(`Unexpected request ${method} ${path}`);
    return handler(init);
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

const summary = (id: string, title: string, overrides: Partial<ProposalSummary> = {}): ProposalSummary => {
  const full = proposal({ id, title });
  const { status, client_name, company_name, current_stage, current_step, created_at, updated_at } = full;
  return { id, title, client_name, company_name, status, current_stage, current_step, created_at, updated_at, ...overrides };
};

const stats = (total: number, completed = total) => ({ total, draft: 0, queued: 0, running: 0, completed, failed: 0 });

function signedIn(routes: Record<string, Handler>) {
  saveAccessToken("tok");
  return routeFetch({
    "GET /auth/me": () => jsonResponse(user),
    "GET /proposals/stats": () => jsonResponse(stats(2)),
    "GET /proposals": () => jsonResponse([summary("a", "Proposal A"), summary("b", "Proposal B")]),
    ...routes,
  });
}

describe("Home", () => {
  it("restores the session and shows totals from the server", async () => {
    signedIn({ "GET /proposals/stats": () => jsonResponse(stats(57, 41)) });
    render(<Home/>);
    expect(await screen.findByText("Proposal A")).toBeInTheDocument();
    expect(await screen.findByText("41")).toBeInTheDocument();
    expect(screen.getByLabelText("57 proposal")).toBeInTheDocument();
  });

  it("returns to sign-in when the session expires, keeping the unsent draft", async () => {
    signedIn({ "POST /proposals": () => jsonResponse({ detail: "Phiên hết hạn" }, 401) });
    render(<Home/>);
    await userEvent.type(await screen.findByLabelText("Tên proposal"), "Đề xuất CRM");
    await userEvent.type(screen.getByLabelText("Khách hàng"), "Acme Retail");
    await userEvent.type(screen.getByLabelText("Công ty của bạn"), "Nova Consulting");
    await userEvent.type(screen.getByLabelText("Client brief"), "Acme needs a unified CRM implementation for sales.");
    await userEvent.type(screen.getByLabelText("Năng lực & dịch vụ cung cấp"), "Discovery, design and delivery.");
    await userEvent.click(screen.getByRole("button", { name: /Khởi chạy Proposal Crew/ }));

    expect(await screen.findByText(/Phiên đăng nhập đã hết hạn/)).toBeInTheDocument();
    expect(getAccessToken()).toBeNull();
    expect(loadDraft(user.id)).toMatchObject({ title: "Đề xuất CRM", client_name: "Acme Retail" });
  });

  it("shows the proposal clicked last even when an earlier click answers later", async () => {
    let answerA: (response: Response) => void = () => {};
    signedIn({
      "GET /proposals/a": () => new Promise<Response>(resolve => { answerA = resolve; }),
      "GET /proposals/b": () => jsonResponse(proposal({ id: "b", title: "Proposal B", final_markdown: "# Nội dung B" })),
    });
    render(<Home/>);
    const sidebar = await screen.findByRole("list", { name: /Gần đây/ });
    await userEvent.click(await within(sidebar).findByText("Proposal A"));
    await userEvent.click(within(sidebar).getByText("Proposal B"));
    expect(await screen.findByRole("heading", { name: "Nội dung B" })).toBeInTheDocument();

    await act(async () => answerA(jsonResponse(proposal({ id: "a", title: "Proposal A", final_markdown: "# Nội dung A" }))));
    expect(screen.getByRole("heading", { name: "Nội dung B" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Nội dung A" })).toBeNull();
  });

  it("signs out on the server and forgets the draft", async () => {
    const fetchMock = signedIn({ "POST /auth/logout": () => new Response(null, { status: 204 }) });
    render(<Home/>);
    await userEvent.type(await screen.findByLabelText("Tên proposal"), "Bản nháp");
    await userEvent.click(screen.getByRole("button", { name: "Đăng xuất" }));

    expect(await screen.findByRole("heading", { name: "Chào mừng trở lại" })).toBeInTheDocument();
    expect(fetchMock.mock.calls.some(([url, init]) => url.endsWith("/auth/logout") && init?.method === "POST")).toBe(true);
    expect(getAccessToken()).toBeNull();
    expect(loadDraft(user.id)).toBeNull();
  });

  it("loads older proposals on demand", async () => {
    const firstPage = Array.from({ length: 20 }, (_, index) => summary(`p${index}`, `Proposal ${index}`));
    signedIn({
      "GET /proposals/stats": () => jsonResponse(stats(21)),
      "GET /proposals?limit=20&offset=0": () => jsonResponse(firstPage),
      "GET /proposals?limit=20&offset=20": () => jsonResponse([summary("old", "Proposal cũ")]),
    });
    render(<Home/>);
    await userEvent.click(await screen.findByRole("button", { name: "Tải thêm" }));
    expect(await screen.findByText("Proposal cũ")).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByRole("button", { name: "Tải thêm" })).toBeNull());
  });

  it("keeps sidebar badges current while a proposal is running", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      let status: "running" | "completed" = "running";
      signedIn({ "GET /proposals": () => jsonResponse([summary("a", "Proposal A", { status })]) });
      render(<Home/>);
      const sidebar = await screen.findByRole("list", { name: /Gần đây/ });
      expect(await within(sidebar).findByText("Đang xử lý")).toBeInTheDocument();
      status = "completed";
      await act(async () => { await vi.advanceTimersByTimeAsync(5100); });
      expect(await within(sidebar).findByText("Hoàn tất")).toBeInTheDocument();
    } finally {
      vi.useRealTimers();
    }
  });
});
