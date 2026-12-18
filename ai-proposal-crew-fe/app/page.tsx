"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { Bot, FileCheck2, FilePlus2, History, Layers3, LogOut, RefreshCw, Sparkles, UserCircle2 } from "lucide-react";
import { AuthScreen } from "@/components/auth-screen";
import { ProposalForm } from "@/components/proposal-form";
import { ProposalWorkspace } from "@/components/proposal-workspace";
import { StatusBadge } from "@/components/status-badge";
import { ApiError, authApi, isOffline, onUnauthorized, proposalApi } from "@/lib/api";
import { clearAccessToken, getAccessToken } from "@/lib/auth";
import { Proposal, ProposalSummary, User } from "@/lib/types";

type SessionState = "checking" | "offline" | "ready";

export default function Home() {
  const [user, setUser] = useState<User | null>(null);
  const [session, setSession] = useState<SessionState>("checking");
  const [sessionNotice, setSessionNotice] = useState("");
  const [proposals, setProposals] = useState<ProposalSummary[]>([]);
  const [selected, setSelected] = useState<Proposal | null>(null);
  const [mode, setMode] = useState<"create" | "workspace">("create");
  const [connected, setConnected] = useState(true);
  const [actionError, setActionError] = useState("");

  const logout = useCallback((notice = "") => {
    clearAccessToken();
    setUser(null);
    setProposals([]);
    setSelected(null);
    setMode("create");
    setSessionNotice(notice);
  }, []);

  useEffect(() => {
    onUnauthorized(() => logout("Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại."));
    return () => onUnauthorized(null);
  }, [logout]);

  const loadList = useCallback(async () => {
    try {
      setProposals(await proposalApi.list());
      setConnected(true);
    } catch (error) {
      if (isOffline(error)) setConnected(false);
    }
  }, []);

  const restoreSession = useCallback(() => {
    if (!getAccessToken()) {
      queueMicrotask(() => setSession("ready"));
      return;
    }
    authApi.me()
      .then(async currentUser => {
        setUser(currentUser);
        setSession("ready");
        await loadList();
      })
      .catch(error => {
        if (error instanceof ApiError && error.status === 401) {
          clearAccessToken();
          setSession("ready");
        } else {
          setSession("offline");
        }
      });
  }, [loadList]);

  useEffect(() => { restoreSession(); }, [restoreSession]);

  /** Apply a fresh copy of a proposal without letting a late response replace another selection. */
  const applyProposal = useCallback((next: Proposal) => {
    setSelected(current => (current && current.id !== next.id ? current : next));
    setProposals(items => {
      const summary: ProposalSummary = {
        id: next.id, title: next.title, client_name: next.client_name, company_name: next.company_name,
        status: next.status, current_stage: next.current_stage, created_at: next.created_at, updated_at: next.updated_at,
      };
      return items.some(item => item.id === next.id)
        ? items.map(item => (item.id === next.id ? summary : item))
        : [summary, ...items];
    });
    setConnected(true);
  }, []);

  const openProposal = async (id: string) => {
    setActionError("");
    try {
      const proposal = await proposalApi.get(id);
      setSelected(proposal);
      setMode("workspace");
      setConnected(true);
    } catch (error) {
      if (isOffline(error)) setConnected(false);
      else setActionError(error instanceof Error ? error.message : "Không mở được proposal.");
    }
  };

  const onCreated = (proposal: Proposal) => {
    setSelected(proposal);
    applyProposal(proposal);
    setMode("workspace");
  };

  const completed = useMemo(() => proposals.filter(item => item.status === "completed").length, [proposals]);

  const authenticated = (currentUser: User) => {
    setSessionNotice("");
    setUser(currentUser);
    void loadList();
  };

  if (session === "checking") return <main className="session-loading"><LoaderMark/></main>;
  if (session === "offline") return <main className="session-loading"><div className="loader-mark offline"><Layers3 size={28} aria-hidden/><span>Không kết nối được backend.</span><button type="button" onClick={() => { setSession("checking"); restoreSession(); }}><RefreshCw size={16} aria-hidden/>Thử lại</button></div></main>;
  if (!user) return <AuthScreen onAuthenticated={authenticated} notice={sessionNotice}/>;

  return <main className="app-shell">
    <aside className="sidebar">
      <div className="brand"><div className="brand-symbol"><Layers3 size={20} aria-hidden/></div><div><strong>ProposalOps</strong><span>AI DEAL STUDIO</span></div></div>
      <nav aria-label="Chế độ"><button type="button" aria-current={mode === "create" ? "page" : undefined} className={mode === "create" ? "active" : ""} onClick={() => setMode("create")}><FilePlus2 size={17} aria-hidden/>Tạo proposal mới</button><button type="button" aria-current={mode === "workspace" ? "page" : undefined} className={mode === "workspace" ? "active" : ""} onClick={() => setMode("workspace")}><Sparkles size={17} aria-hidden/>Crew workspace</button></nav>
      <div className="history-heading"><span><History size={14} aria-hidden/>Gần đây</span><em>{proposals.length}</em></div>
      <div className="history-list">{proposals.map(item => <button type="button" key={item.id} className={selected?.id === item.id ? "selected" : ""} onClick={() => void openProposal(item.id)}><span>{item.title}</span><small>{item.client_name}</small><StatusBadge status={item.status}/></button>)}</div>
      <div className="sidebar-profile"><UserCircle2 size={20} aria-hidden/><div><strong>{user.full_name}</strong><span>{user.email}</span></div><button type="button" onClick={() => logout()} aria-label="Đăng xuất" title="Đăng xuất"><LogOut size={17} aria-hidden/></button></div>
      <div className="sidebar-foot"><div className="mini-bot"><Bot size={17} aria-hidden/></div><div><strong>4-agent crew</strong><span>Requirements → Proposal</span></div></div>
    </aside>
    <section className="main-area">
      <header className="topbar"><div><span className="eyebrow">PROPOSAL OPERATIONS</span><h1>{mode === "create" ? "Biến client brief thành proposal thuyết phục." : "Proposal workspace"}</h1></div><div className="top-metrics"><div><FileCheck2 size={17} aria-hidden/><span><strong>{completed}</strong> hoàn tất</span></div><div className={connected ? "connection online" : "connection"}><i/>{connected ? "API connected" : "Backend offline"}</div></div></header>
      {!connected && <div className="offline-banner" role="alert">Không kết nối được backend. Hãy kiểm tra FastAPI tại cổng 8000.</div>}
      {actionError && <div className="offline-banner" role="alert">{actionError}</div>}
      {mode === "create"
        ? <div className="create-layout"><ProposalForm onCreated={onCreated}/><ProposalWorkspace proposal={selected} onChange={applyProposal}/></div>
        : <ProposalWorkspace proposal={selected} onChange={applyProposal}/>}
    </section>
  </main>;
}

function LoaderMark() {
  return <div className="loader-mark" role="status"><Layers3 size={28} aria-hidden/><span>Đang tải workspace…</span></div>;
}
