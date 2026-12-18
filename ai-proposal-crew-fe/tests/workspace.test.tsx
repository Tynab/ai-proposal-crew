import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { SafeMarkdown, safeUrl } from "@/components/markdown";
import { ProposalForm } from "@/components/proposal-form";
import { ProposalWorkspace } from "@/components/proposal-workspace";
import { loadDraft } from "@/lib/draft";
import { jsonResponse, mockFetch, proposal } from "./helpers";

describe("SafeMarkdown", () => {
  it("never loads images, only shows their alt text", () => {
    const { container } = render(<SafeMarkdown>{"Hi ![chart](https://evil.example/leak?d=secret) there"}</SafeMarkdown>);
    expect(container.querySelector("img")).toBeNull();
    expect(container).toHaveTextContent("[chart]");
    expect(container.innerHTML).not.toContain("evil.example");
  });

  it("keeps web links but drops script and relative ones", () => {
    const { container } = render(<SafeMarkdown>{"[site](https://acme.example) [bad](javascript:alert(1)) [local](/admin)"}</SafeMarkdown>);
    const links = container.querySelectorAll("a");
    expect(links).toHaveLength(1);
    expect(links[0]).toHaveAttribute("href", "https://acme.example");
    expect(links[0]).toHaveAttribute("rel", "noopener noreferrer nofollow");
    expect(container).toHaveTextContent("bad");
    expect(container).toHaveTextContent("local");
  });

  it.each([
    ["https://a.example/x", "https://a.example/x"],
    ["mailto:sales@a.example", "mailto:sales@a.example"],
    ["javascript:alert(1)", ""],
    ["data:text/html,hi", ""],
    ["//evil.example", ""],
  ])("safeUrl(%s)", (input, expected) => {
    expect(safeUrl(input)).toBe(expected);
  });
});

describe("ProposalWorkspace tabs", () => {
  it("follows the WAI-ARIA tabs pattern", async () => {
    render(<ProposalWorkspace proposal={proposal()} onChange={vi.fn()}/>);
    const first = screen.getByRole("tab", { name: "Proposal" });
    const panel = screen.getByRole("tabpanel");
    expect(first).toHaveAttribute("aria-controls", panel.id);
    expect(panel).toHaveAttribute("aria-labelledby", first.id);
    expect(screen.getByRole("tab", { name: "Risks" })).toHaveAttribute("tabindex", "-1");

    first.focus();
    await userEvent.keyboard("{ArrowRight}");
    const requirements = screen.getByRole("tab", { name: "Requirements" });
    expect(requirements).toHaveFocus();
    expect(requirements).toHaveAttribute("aria-selected", "true");
    await userEvent.keyboard("{End}");
    expect(screen.getByRole("tab", { name: "Risks" })).toHaveFocus();
    await userEvent.keyboard("{ArrowRight}");
    expect(screen.getByRole("tab", { name: "Proposal" })).toHaveFocus();
  });

  it("shows how many agents have finished", () => {
    render(<ProposalWorkspace proposal={proposal({ status: "running", current_step: 2, final_markdown: null })} onChange={vi.fn()}/>);
    const steps = screen.getAllByRole("listitem");
    expect(steps.map(step => step.className)).toEqual(["done", "done", "active", ""]);
    expect(steps[2]).toHaveAttribute("aria-current", "step");
  });

  it("announces status changes politely", () => {
    const { container } = render(<ProposalWorkspace proposal={proposal({ status: "running", current_stage: "Risk Reviewer đang rà soát", final_markdown: null })} onChange={vi.fn()}/>);
    expect(container.querySelector("[aria-live=polite]")).toHaveTextContent("Đang xử lý: Risk Reviewer đang rà soát");
  });
});

describe("ProposalWorkspace polling", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => {
    vi.useRealTimers();
    Object.defineProperty(document, "hidden", { configurable: true, value: false });
  });

  it("waits for each request before starting the next", async () => {
    let resolve: (response: Response) => void = () => {};
    const fetchMock = vi.fn(() => new Promise<Response>(done => { resolve = done; }));
    vi.stubGlobal("fetch", fetchMock);
    render(<ProposalWorkspace proposal={proposal({ status: "running", final_markdown: null })} onChange={vi.fn()}/>);

    await vi.advanceTimersByTimeAsync(2600);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    await vi.advanceTimersByTimeAsync(10_000); // the first request is still pending
    expect(fetchMock).toHaveBeenCalledTimes(1);
    await act(async () => resolve(jsonResponse(proposal({ status: "running", final_markdown: null }))));
    await vi.advanceTimersByTimeAsync(2600);
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("pauses while the tab is hidden and resumes when it is shown", async () => {
    const running = proposal({ status: "running", final_markdown: null });
    const fetchMock = vi.fn(async () => jsonResponse(running));
    vi.stubGlobal("fetch", fetchMock);
    Object.defineProperty(document, "hidden", { configurable: true, value: true });
    render(<ProposalWorkspace proposal={running} onChange={vi.fn()}/>);

    await vi.advanceTimersByTimeAsync(20_000);
    expect(fetchMock).not.toHaveBeenCalled();

    Object.defineProperty(document, "hidden", { configurable: true, value: false });
    await act(async () => { document.dispatchEvent(new Event("visibilitychange")); });
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });
});

describe("ProposalForm draft", () => {
  it("keeps typed text across a remount and forgets it once sent", async () => {
    const first = render(<ProposalForm userId="u1" onCreated={vi.fn()}/>);
    await userEvent.type(screen.getByLabelText("Tên proposal"), "Đề xuất CRM");
    first.unmount();
    expect(loadDraft("u1")).toMatchObject({ title: "Đề xuất CRM" });

    render(<ProposalForm userId="u1" onCreated={vi.fn()}/>);
    expect(screen.getByLabelText("Tên proposal")).toHaveValue("Đề xuất CRM");
    expect(loadDraft("u2")).toBeNull();

    mockFetch(jsonResponse(proposal({ status: "queued" }), 201));
    await userEvent.type(screen.getByLabelText("Khách hàng"), "Acme Retail");
    await userEvent.type(screen.getByLabelText("Công ty của bạn"), "Nova Consulting");
    await userEvent.type(screen.getByLabelText("Client brief"), "Acme needs a unified CRM implementation for sales.");
    await userEvent.type(screen.getByLabelText("Năng lực & dịch vụ cung cấp"), "Discovery, design and delivery.");
    await userEvent.click(screen.getByRole("button", { name: /Khởi chạy Proposal Crew/ }));
    await vi.waitFor(() => expect(loadDraft("u1")).toBeNull());
  });

  it("ignores a damaged draft", () => {
    window.sessionStorage.setItem("proposalops_draft:u1", "{not json");
    render(<ProposalForm userId="u1" onCreated={vi.fn()}/>);
    expect(screen.getByLabelText("Tên proposal")).toHaveValue("");
  });
});
