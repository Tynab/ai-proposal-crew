"use client";

import { KeyboardEvent, useEffect, useRef, useState } from "react";
import { AlertTriangle, Bot, Check, Copy, Download, FileText, Play, RefreshCw, ShieldCheck, Workflow } from "lucide-react";
import { proposalApi } from "@/lib/api";
import { isActive, markdownFileName } from "@/lib/format";
import { Proposal } from "@/lib/types";
import { SafeMarkdown } from "./markdown";
import { StatusBadge, statusLabels } from "./status-badge";

type Tab = "proposal" | "requirements" | "solution" | "risks";
export const POLL_INTERVAL_MS = 2500;

const AGENTS = ["Requirements Analyst", "Solution Architect", "Risk Reviewer", "Proposal Writer"];

function JsonPanel({ value }: { value: Record<string, unknown> | null }) {
  if (!value) return <EmptyState/>;
  return <pre className="json-panel">{JSON.stringify(value, null, 2)}</pre>;
}

function EmptyState() {
  return <div className="empty-result"><Bot size={28} aria-hidden/><strong>Crew chưa hoàn tất bước này</strong><span>Kết quả sẽ xuất hiện tự động khi workflow hoàn thành.</span></div>;
}

const tabs: { id: Tab; label: string; icon?: typeof FileText }[] = [
  { id: "proposal", label: "Proposal", icon: FileText },
  { id: "requirements", label: "Requirements" },
  { id: "solution", label: "Solution" },
  { id: "risks", label: "Risks", icon: ShieldCheck },
];

/**
 * Polls one proposal while it is queued or running. Each request starts only after the previous one
 * finished (no pile-up on a slow network), and polling pauses while the tab is hidden.
 */
function usePolling(proposalId: string | undefined, active: boolean, onUpdate: (proposal: Proposal) => void) {
  const onUpdateRef = useRef(onUpdate);
  useEffect(() => { onUpdateRef.current = onUpdate; }, [onUpdate]);

  useEffect(() => {
    if (!proposalId || !active) return;
    let stopped = false;
    let inFlight = false;
    let timer: number | undefined;

    const schedule = () => {
      window.clearTimeout(timer);
      if (!stopped && !document.hidden) timer = window.setTimeout(tick, POLL_INTERVAL_MS);
    };
    const tick = async () => {
      if (stopped || inFlight) return;
      inFlight = true;
      try {
        const next = await proposalApi.get(proposalId);
        if (!stopped) onUpdateRef.current(next);
      } catch {
        // Keep polling: the next request may succeed.
      } finally {
        inFlight = false;
        schedule();
      }
    };
    const onVisibility = () => {
      if (document.hidden) window.clearTimeout(timer);
      else if (!inFlight) void tick();
    };

    schedule();
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      stopped = true;
      window.clearTimeout(timer);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [proposalId, active]);
}

export function ProposalWorkspace({ proposal, onChange }: { proposal: Proposal | null; onChange: (proposal: Proposal) => void }) {
  const [tab, setTab] = useState<Tab>("proposal");
  const [copied, setCopied] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const tabRefs = useRef<Record<Tab, HTMLButtonElement | null>>({ proposal: null, requirements: null, solution: null, risks: null });

  const active = proposal ? isActive(proposal.status) : false;
  usePolling(proposal?.id, active, onChange);

  if (!proposal) return <section className="workspace empty-workspace"><div className="crew-orbit"><Bot size={32} aria-hidden/><i/><i/></div><span className="eyebrow">AI PROPOSAL CREW</span><h2>Bốn chuyên gia. Một proposal thống nhất.</h2><p>Tạo cơ hội mới để bắt đầu workflow phân tích yêu cầu, thiết kế giải pháp, rà soát rủi ro và soạn thảo.</p><div className="agent-strip"><span>01 Analyst</span><span>02 Architect</span><span>03 Reviewer</span><span>04 Writer</span></div></section>;

  const act = async (action: () => Promise<Proposal>) => {
    setBusy(true); setError("");
    try { onChange(await action()); }
    catch (reason) { setError(reason instanceof Error ? reason.message : "Không thực hiện được thao tác."); }
    finally { setBusy(false); }
  };
  const refresh = () => act(() => proposalApi.get(proposal.id));
  const run = () => act(() => proposalApi.run(proposal.id));
  const download = () => {
    if (!proposal.final_markdown) return;
    const url = URL.createObjectURL(new Blob([proposal.final_markdown], { type: "text/markdown;charset=utf-8" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = markdownFileName(proposal.title);
    link.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 0);
  };
  const copy = async () => {
    if (!proposal.final_markdown) return;
    try {
      await navigator.clipboard.writeText(proposal.final_markdown);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      setError("Trình duyệt không cho phép sao chép. Hãy dùng Tải MD.");
    }
  };
  const onTabKey = (event: KeyboardEvent<HTMLDivElement>) => {
    const index = tabs.findIndex(item => item.id === tab);
    const moves: Record<string, number> = { ArrowRight: index + 1, ArrowLeft: index - 1, Home: 0, End: tabs.length - 1 };
    if (!(event.key in moves)) return;
    event.preventDefault();
    const next = tabs[(moves[event.key] + tabs.length) % tabs.length].id;
    setTab(next);
    tabRefs.current[next]?.focus();
  };
  const step = Math.min(Math.max(proposal.current_step ?? 0, 0), AGENTS.length);

  return <section className="workspace" aria-labelledby="workspace-title">
    <header className="workspace-header">
      <div><div className="title-line"><h2 id="workspace-title">{proposal.title}</h2><StatusBadge status={proposal.status}/></div><p>{proposal.client_name} · {proposal.current_stage}</p></div>
      <div className="workspace-actions">
        <button type="button" onClick={() => void refresh()} disabled={busy} aria-busy={busy} aria-label="Làm mới" title="Làm mới"><RefreshCw size={16} aria-hidden/></button>
        <button type="button" onClick={() => void copy()} disabled={!proposal.final_markdown}>{copied ? <Check size={16} aria-hidden/> : <Copy size={16} aria-hidden/>}<span>{copied ? "Đã chép" : "Copy"}</span></button>
        <button type="button" onClick={download} disabled={!proposal.final_markdown}><Download size={16} aria-hidden/><span>Tải MD</span></button>
      </div>
    </header>
    <p className="sr-only" aria-live="polite">{`${statusLabels[proposal.status] ?? proposal.status}: ${proposal.current_stage}`}</p>
    {error && <p className="inline-error" role="alert">{error}</p>}
    {active ? <div className="running-panel"><div className="running-top"><Workflow size={18} aria-hidden/><div><strong>{proposal.status === "queued" ? "Đang chờ tới lượt chạy" : "Multi-agent workflow đang chạy"}</strong><span>Có thể mất vài phút. Bạn không cần giữ tab này ở foreground.</span></div></div>
      <ol className="workflow-steps" aria-label="Tiến độ các agent">{AGENTS.map((agent, index) => {
        const state = index < step ? "done" : index === step && proposal.status === "running" ? "active" : "";
        return <li key={agent} className={state} aria-current={state === "active" ? "step" : undefined}>{agent}{state === "done" ? <span className="sr-only"> (xong)</span> : null}</li>;
      })}</ol></div> : null}
    {proposal.status === "draft" ? <div className="draft-panel"><Play size={18} aria-hidden/><div><strong>Proposal chưa được chạy</strong><p>Bấm Chạy Crew để bốn agent bắt đầu làm việc.</p></div><button type="button" onClick={() => void run()} disabled={busy} aria-busy={busy}>Chạy Crew</button></div> : null}
    {proposal.status === "failed" ? <div className="failed-panel" role="alert"><AlertTriangle size={19} aria-hidden/><div><strong>Crew không hoàn tất</strong><p>{proposal.error_message}</p></div><button type="button" onClick={() => void run()} disabled={busy} aria-busy={busy}>Chạy lại</button></div> : null}
    <div className="result-tabs" role="tablist" aria-label="Kết quả" onKeyDown={onTabKey}>
      {tabs.map(item => {
        const Icon = item.icon;
        const selected = tab === item.id;
        return <button key={item.id} ref={element => { tabRefs.current[item.id] = element; }} id={`tab-${item.id}`} type="button" role="tab" aria-selected={selected} aria-controls="result-panel" tabIndex={selected ? 0 : -1} className={selected ? "active" : ""} onClick={() => setTab(item.id)}>{Icon ? <Icon size={15} aria-hidden/> : null}{item.label}</button>;
      })}
    </div>
    <div className="result-body" role="tabpanel" id="result-panel" aria-labelledby={`tab-${tab}`} tabIndex={0}>
      {tab === "proposal" ? proposal.final_markdown ? <article className="markdown"><SafeMarkdown>{proposal.final_markdown}</SafeMarkdown></article> : <EmptyState/> : null}
      {tab === "requirements" ? <JsonPanel value={proposal.requirements_analysis}/> : null}
      {tab === "solution" ? <JsonPanel value={proposal.solution_plan}/> : null}
      {tab === "risks" ? <JsonPanel value={proposal.risk_review}/> : null}
    </div>
  </section>;
}
