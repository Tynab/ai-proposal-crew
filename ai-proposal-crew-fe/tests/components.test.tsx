import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { AuthScreen } from "@/components/auth-screen";
import { ProposalForm } from "@/components/proposal-form";
import { ProposalWorkspace } from "@/components/proposal-workspace";
import { StatusBadge } from "@/components/status-badge";
import { getAccessToken } from "@/lib/auth";
import { jsonResponse, mockFetch, proposal, user } from "./helpers";

describe("StatusBadge", () => {
  it.each([
    ["draft", "Bản nháp"],
    ["queued", "Đang chờ"],
    ["running", "Đang xử lý"],
    ["completed", "Hoàn tất"],
    ["failed", "Có lỗi"],
  ] as const)("labels %s", (status, label) => {
    render(<StatusBadge status={status}/>);
    expect(screen.getByText(label)).toBeInTheDocument();
  });
});

describe("AuthScreen", () => {
  it("logs in, stores the token and reports the user", async () => {
    const fetchMock = mockFetch(jsonResponse({ access_token: "tok", token_type: "bearer", user }));
    const onAuthenticated = vi.fn();
    render(<AuthScreen onAuthenticated={onAuthenticated}/>);
    await userEvent.type(screen.getByLabelText("Email"), "an@example.com");
    await userEvent.type(screen.getByLabelText("Mật khẩu"), "a-secure-password");
    const submit = screen.getAllByRole("button", { name: /Đăng nhập/ }).find(button => button.getAttribute("type") === "submit");
    await userEvent.click(submit!);

    await waitFor(() => expect(onAuthenticated).toHaveBeenCalledWith(user));
    expect(getAccessToken()).toBe("tok");
    expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toEqual({ email: "an@example.com", password: "a-secure-password" });
  });

  it("shows readable validation errors when registering", async () => {
    mockFetch(jsonResponse({ detail: [{ loc: ["body", "email"], msg: "value is not a valid email address" }] }, 422));
    render(<AuthScreen onAuthenticated={vi.fn()}/>);
    await userEvent.click(screen.getByRole("button", { name: "Đăng ký" }));
    await userEvent.type(screen.getByLabelText("Họ và tên"), "Minh Anh");
    await userEvent.type(screen.getByLabelText("Email"), "an@example.com");
    await userEvent.type(screen.getByLabelText("Mật khẩu"), "a-secure-password");
    await userEvent.click(screen.getByRole("button", { name: /Tạo tài khoản/ }));

    expect(await screen.findByRole("alert")).toHaveTextContent("email: value is not a valid email address");
  });

  it("shows a notice after the session expires", () => {
    render(<AuthScreen onAuthenticated={vi.fn()} notice="Phiên đăng nhập đã hết hạn."/>);
    expect(screen.getByRole("status")).toHaveTextContent("Phiên đăng nhập đã hết hạn.");
  });
});

describe("ProposalForm", () => {
  it("submits the form and resets it", async () => {
    const created = proposal({ status: "queued" });
    const fetchMock = mockFetch(jsonResponse(created, 201));
    const onCreated = vi.fn();
    render(<ProposalForm userId="u1" onCreated={onCreated}/>);
    await userEvent.type(screen.getByLabelText("Tên proposal"), "Đề xuất CRM");
    await userEvent.type(screen.getByLabelText("Khách hàng"), "Acme Retail");
    await userEvent.type(screen.getByLabelText("Công ty của bạn"), "Nova Consulting");
    await userEvent.type(screen.getByLabelText("Client brief"), "Acme needs a unified CRM implementation for sales.");
    await userEvent.type(screen.getByLabelText("Năng lực & dịch vụ cung cấp"), "Discovery, design and delivery.");
    await userEvent.click(screen.getByRole("button", { name: /Khởi chạy Proposal Crew/ }));

    await waitFor(() => expect(onCreated).toHaveBeenCalledWith(created));
    const body = JSON.parse(fetchMock.mock.calls[0][1].body);
    expect(body).toMatchObject({ title: "Đề xuất CRM", language: "Tiếng Việt", auto_run: true });
    expect(screen.getByLabelText("Tên proposal")).toHaveValue("");
  });

  it("keeps the input and shows the error when creation fails", async () => {
    mockFetch(jsonResponse({ detail: "Máy chủ đang bận" }, 503));
    render(<ProposalForm userId="u1" onCreated={vi.fn()}/>);
    await userEvent.type(screen.getByLabelText("Tên proposal"), "Đề xuất CRM");
    await userEvent.type(screen.getByLabelText("Khách hàng"), "Acme Retail");
    await userEvent.type(screen.getByLabelText("Công ty của bạn"), "Nova Consulting");
    await userEvent.type(screen.getByLabelText("Client brief"), "Acme needs a unified CRM implementation for sales.");
    await userEvent.type(screen.getByLabelText("Năng lực & dịch vụ cung cấp"), "Discovery, design and delivery.");
    await userEvent.click(screen.getByRole("button", { name: /Khởi chạy Proposal Crew/ }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Máy chủ đang bận");
    expect(screen.getByLabelText("Tên proposal")).toHaveValue("Đề xuất CRM");
  });
});

describe("ProposalWorkspace", () => {
  it("shows the empty state without a proposal", () => {
    render(<ProposalWorkspace proposal={null} onChange={vi.fn()}/>);
    expect(screen.getByText("Bốn chuyên gia. Một proposal thống nhất.")).toBeInTheDocument();
  });

  it("renders the markdown and switches tabs", async () => {
    render(<ProposalWorkspace proposal={proposal()} onChange={vi.fn()}/>);
    expect(screen.getByRole("heading", { name: "Proposal" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("tab", { name: "Requirements" }));
    expect(screen.getByText(/"executive_need": "CRM"/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("tab", { name: "Solution" }));
    expect(screen.getByText("Crew chưa hoàn tất bước này")).toBeInTheDocument();
  });

  it("runs a draft proposal", async () => {
    const queued = proposal({ status: "queued", final_markdown: null });
    const fetchMock = mockFetch(jsonResponse(queued, 202));
    const onChange = vi.fn();
    render(<ProposalWorkspace proposal={proposal({ status: "draft", final_markdown: null })} onChange={onChange}/>);
    await userEvent.click(screen.getByRole("button", { name: "Chạy Crew" }));
    await waitFor(() => expect(onChange).toHaveBeenCalledWith(queued));
    expect(fetchMock.mock.calls[0][0]).toBe("/api/backend/v1/proposals/p1/run");
  });

  it("shows an error when retry fails instead of failing silently", async () => {
    mockFetch(jsonResponse({ detail: "Proposal đang được xử lý." }, 409));
    render(<ProposalWorkspace proposal={proposal({ status: "failed", error_message: "boom" })} onChange={vi.fn()}/>);
    expect(screen.getByText("boom")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Chạy lại" }));
    expect(await screen.findByText("Proposal đang được xử lý.")).toBeInTheDocument();
  });

  it("polls while the crew is running", async () => {
    vi.useFakeTimers();
    try {
      const done = proposal();
      const fetchMock = mockFetch(jsonResponse(done));
      const onChange = vi.fn();
      render(<ProposalWorkspace proposal={proposal({ status: "running", final_markdown: null })} onChange={onChange}/>);
      expect(screen.getByText("Multi-agent workflow đang chạy")).toBeInTheDocument();
      await vi.advanceTimersByTimeAsync(2600);
      expect(fetchMock).toHaveBeenCalledWith("/api/backend/v1/proposals/p1", expect.anything());
      expect(onChange).toHaveBeenCalledWith(done);
    } finally {
      vi.useRealTimers();
    }
  });

  it("does not poll a finished proposal", async () => {
    vi.useFakeTimers();
    try {
      const fetchMock = mockFetch();
      render(<ProposalWorkspace proposal={proposal()} onChange={vi.fn()}/>);
      await vi.advanceTimersByTimeAsync(10_000);
      expect(fetchMock).not.toHaveBeenCalled();
    } finally {
      vi.useRealTimers();
    }
  });
});
