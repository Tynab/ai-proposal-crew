"use client";

import { useEffect, useRef, useState } from "react";
import { AlertTriangle, Bot, Check, Copy, Download, FileText, Play, RefreshCw, ShieldCheck, Workflow } from "lucide-react";
import ReactMarkdown from "react-markdown";
import { proposalApi } from "@/lib/api";
import { isActive, markdownFileName } from "@/lib/format";
import { Proposal } from "@/lib/types";
import { StatusBadge } from "./status-badge";

type Tab = "proposal" | "requirements" | "solution" | "risks";
const POLL_INTERVAL_MS = 2500;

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

export function ProposalWorkspace({ proposal, onChange }: { proposal: Proposal | null; onChange: (proposal: Proposal) => void }) {
  const [tab, setTab] = useState<Tab>("proposal");
  const [copied, setCopied] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const onChangeRef = useRef(onChange);
  useEffect(() => { onChangeRef.current = onChange; }, [onChange]);

  const proposalId = proposal?.id;
  const active = proposal ? isActive(proposal.status) : false;

  useEffect(() => {
    if (!proposalId || !active) return;
    let cancelled = false;
    const timer = window.setInterval(() => {
      proposalApi.get(proposalId)
        .then(next => { if (!cancelled) onChangeRef.current(next); })
        .catch(() => { /* keep polling; the next tick may succeed */ });
    }, POLL_INTERVAL_MS);
    return () => { cancelled = true; window.clearInterval(timer); };
  }, [proposalId, active]);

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

  return <section className="workspace">
    <header className="workspace-header">
      <div><div className="title-line"><h2>{proposal.title}</h2><StatusBadge status={proposal.status}/></div><p>{proposal.client_name} · {proposal.current_stage}</p></div>
      <div className="workspace-actions">
        <button type="button" onClick={() => void refresh()} disabled={busy} aria-label="Làm mới" title="Làm mới"><RefreshCw size={16} aria-hidden/></button>
        <button type="button" onClick={() => void copy()} disabled={!proposal.final_markdown}>{copied ? <Check size={16} aria-hidden/> : <Copy size={16} aria-hidden/>}<span>{copied ? "Đã chép" : "Copy"}</span></button>
        <button type="button" onClick={download} disabled={!proposal.final_markdown}><Download size={16} aria-hidden/><span>Tải MD</span></button>
      </div>
    </header>
    {error && <p className="inline-error" role="alert">{error}</p>}
    {active ? <div className="running-panel" role="status"><div className="running-top"><Workflow size={18} aria-hidden/><div><strong>{proposal.status === "queued" ? "Đang chờ tới lượt chạy" : "Multi-agent workflow đang chạy"}</strong><span>Có thể mất vài phút. Bạn không cần giữ tab này ở foreground.</span></div></div><div className="workflow-steps"><span className="active">Requirements Analyst</span><i/><span>Solution Architect</span><i/><span>Risk Reviewer</span><i/><span>Proposal Writer</span></div></div> : null}
    {proposal.status === "draft" ? <div className="draft-panel"><Play size={18} aria-hidden/><div><strong>Proposal chưa được chạy</strong><p>Bấm Chạy Crew để bốn agent bắt đầu làm việc.</p></div><button type="button" onClick={() => void run()} disabled={busy}>Chạy Crew</button></div> : null}
    {proposal.status === "failed" ? <div className="failed-panel" role="alert"><AlertTriangle size={19} aria-hidden/><div><strong>Crew không hoàn tất</strong><p>{proposal.error_message}</p></div><button type="button" onClick={() => void run()} disabled={busy}>Chạy lại</button></div> : null}
    <nav className="result-tabs" role="tablist" aria-label="Kết quả">
      {tabs.map(item => {
        const Icon = item.icon;
        return <button key={item.id} type="button" role="tab" aria-selected={tab === item.id} className={tab === item.id ? "active" : ""} onClick={() => setTab(item.id)}>{Icon ? <Icon size={15} aria-hidden/> : null}{item.label}</button>;
      })}
    </nav>
    <div className="result-body" role="tabpanel">
      {tab === "proposal" ? proposal.final_markdown ? <article className="markdown"><ReactMarkdown>{proposal.final_markdown}</ReactMarkdown></article> : <EmptyState/> : null}
      {tab === "requirements" ? <JsonPanel value={proposal.requirements_analysis}/> : null}
      {tab === "solution" ? <JsonPanel value={proposal.solution_plan}/> : null}
      {tab === "risks" ? <JsonPanel value={proposal.risk_review}/> : null}
    </div>
  </section>;
}
