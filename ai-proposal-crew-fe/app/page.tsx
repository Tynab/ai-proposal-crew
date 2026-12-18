"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { Bot, FileCheck2, FilePlus2, History, Layers3, LogOut, RefreshCw, Sparkles, UserCircle2 } from "lucide-react";
import { AuthScreen } from "@/components/auth-screen";
import { ProposalForm } from "@/components/proposal-form";
import { ProposalWorkspace } from "@/components/proposal-workspace";
import { StatusBadge } from "@/components/status-badge";
import { ApiError, authApi, isOffline, onUnauthorized, PAGE_SIZE, proposalApi } from "@/lib/api";
import { clearAccessToken, getAccessToken } from "@/lib/auth";
import { clearDraft } from "@/lib/draft";
import { isActive } from "@/lib/format";
import { Proposal, ProposalStats, ProposalSummary, User } from "@/lib/types";

type SessionState = "checking" | "offline" | "ready";
const LIST_REFRESH_MS = 5000;

const newer = (next: { updated_at: string }, current: { updated_at: string }) =>
  Date.parse(next.updated_at) >= Date.parse(current.updated_at);

function toSummary(proposal: Proposal): ProposalSummary {
  const { id, title, client_name, company_name, status, current_stage, current_step, created_at, updated_at } = proposal;
  return { id, title, client_name, company_name, status, current_stage, current_step, created_at, updated_at };
}

export default function Home() {
  const [user, setUser] = useState<User | null>(null);
  const [session, setSession] = useState<SessionState>("checking");
  const [sessionNotice, setSessionNotice] = useState("");
  const [proposals, setProposals] = useState<ProposalSummary[]>([]);
  const [stats, setStats] = useState<ProposalStats | null>(null);
  const [selected, setSelected] = useState<Proposal | null>(null);
  const [mode, setMode] = useState<"create" | "workspace">("create");
  const [connected, setConnected] = useState(true);
  const [actionError, setActionError] = useState("");
  /** The proposal the user clicked last: an older, slower response must not replace it. */
  const requestedId = useRef<string | null>(null);

  const resetWorkspace = useCallback(() => {
    requestedId.current = null;
    setUser(null);
    setProposals([]);
    setStats(null);
    setSelected(null);
    setMode("create");
  }, []);

  /** The session expired: keep the unsent draft so it comes back after signing in again. */
  const expire = useCallback(() => {
    clearAccessToken();
    resetWorkspace();
    setSessionNotice("Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại. Nội dung đang soạn vẫn được giữ.");
  }, [resetWorkspace]);

  const logout = async () => {
    if (user) clearDraft(user.id);
    try { await authApi.logout(); } catch { /* the token is dropped locally either way */ }
    clearAccessToken();
    resetWorkspace();
    setSessionNotice("");
  };

  useEffect(() => {
    onUnauthorized(expire);
    return () => onUnauthorized(null);
  }, [expire]);

  /** Reloads the first page and the totals, keeping any older pages already loaded. */
  const loadList = useCallback(async () => {
    try {
      const [page, totals] = await Promise.all([proposalApi.list(0), proposalApi.stats()]);
      setProposals(items => {
        const fresh = new Set(page.map(item => item.id));
        return [...page, ...items.slice(PAGE_SIZE).filter(item => !fresh.has(item.id))];
      });
      setStats(totals);
      setConnected(true);
    } catch (error) {
      if (isOffline(error)) setConnected(false);
    }
  }, []);

  const loadMore = async () => {
    try {
      const page = await proposalApi.list(proposals.length);
      setProposals(items => [...items, ...page.filter(item => !items.some(existing => existing.id === item.id))]);
    } catch (error) {
      if (isOffline(error)) setConnected(false);
      else setActionError(error instanceof Error ? error.message : "Không tải thêm được.");
    }
  };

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

  // While anything is queued or running, refresh the list so its badges and totals stay current.
  const anyActive = proposals.some(item => isActive(item.status));
  useEffect(() => {
    if (!user || !anyActive) return;
    const timer = window.setInterval(() => { if (!document.hidden) void loadList(); }, LIST_REFRESH_MS);
    return () => window.clearInterval(timer);
  }, [user, anyActive, loadList]);

  /** Applies a fresh copy of a proposal; ignores copies older than what is shown. */
  const applyProposal = useCallback((next: Proposal) => {
    setSelected(current => {
      if (current && current.id !== next.id) return current;
      return current && !newer(next, current) ? current : next;
    });
    setProposals(items => {
      const existing = items.find(item => item.id === next.id);
      if (!existing) return [toSummary(next), ...items];
      if (!newer(next, existing)) return items;
      return items.map(item => (item.id === next.id ? toSummary(next) : item));
    });
    setConnected(true);
  }, []);

  const openProposal = async (id: string) => {
    requestedId.current = id;
    setActionError("");
    try {
      const proposal = await proposalApi.get(id);
      if (requestedId.current !== id) return;
      setSelected(proposal);
      setMode("workspace");
      setConnected(true);
    } catch (error) {
      if (requestedId.current !== id) return;
      if (isOffline(error)) setConnected(false);
      else setActionError(error instanceof Error ? error.message : "Không mở được proposal.");
    }
  };

  const onCreated = (proposal: Proposal) => {
    requestedId.current = proposal.id;
    setSelected(proposal);
    applyProposal(proposal);
    setMode("workspace");
    void loadList();
  };

  const authenticated = (currentUser: User) => {
    setSessionNotice("");
    setUser(currentUser);
    void loadList();
  };

  if (session === "checking") return <main className="session-loading"><LoaderMark/></main>;
  if (session === "offline") return <main className="session-loading"><div className="loader-mark offline"><Layers3 size={28} aria-hidden/><span>Không kết nối được backend.</span><button type="button" onClick={() => { setSession("checking"); restoreSession(); }}><RefreshCw size={16} aria-hidden/>Thử lại</button></div></main>;
  if (!user) return <AuthScreen onAuthenticated={authenticated} notice={sessionNotice}/>;

  const total = stats?.total ?? proposals.length;
  const hasMore = proposals.length < total;
  const completed = stats?.completed ?? proposals.filter(item => item.status === "completed").length;
  const workspace = <ProposalWorkspace key={selected?.id ?? "none"} proposal={selected} onChange={applyProposal}/>;

  return <main className="app-shell">
    <aside className="sidebar">
      <div className="brand"><div className="brand-symbol"><Layers3 size={20} aria-hidden/></div><div><strong>ProposalOps</strong><span>AI DEAL STUDIO</span></div></div>
      <nav aria-label="Chế độ"><button type="button" aria-current={mode === "create" ? "page" : undefined} className={mode === "create" ? "active" : ""} onClick={() => setMode("create")}><FilePlus2 size={17} aria-hidden/>Tạo proposal mới</button><button type="button" aria-current={mode === "workspace" ? "page" : undefined} className={mode === "workspace" ? "active" : ""} onClick={() => setMode("workspace")}><Sparkles size={17} aria-hidden/>Crew workspace</button></nav>
      <div className="history-heading"><span id="history-title"><History size={14} aria-hidden/>Gần đây</span><em aria-label={`${total} proposal`}>{total}</em></div>
      <div className="history-list" role="list" aria-labelledby="history-title">
        {proposals.map(item => <div role="listitem" key={item.id}><button type="button" aria-current={selected?.id === item.id ? "true" : undefined} className={selected?.id === item.id ? "selected" : ""} onClick={() => void openProposal(item.id)}><span>{item.title}</span><small>{item.client_name}</small><StatusBadge status={item.status}/></button></div>)}
        {hasMore ? <button type="button" className="history-more" onClick={() => void loadMore()}>Tải thêm</button> : null}
      </div>
      <div className="sidebar-profile"><UserCircle2 size={20} aria-hidden/><div><strong>{user.full_name}</strong><span>{user.email}</span></div><button type="button" onClick={() => void logout()} aria-label="Đăng xuất" title="Đăng xuất (mọi thiết bị)"><LogOut size={17} aria-hidden/></button></div>
      <div className="sidebar-foot"><div className="mini-bot"><Bot size={17} aria-hidden/></div><div><strong>4-agent crew</strong><span>Requirements → Proposal</span></div></div>
    </aside>
    <section className="main-area">
      <header className="topbar"><div><span className="eyebrow">PROPOSAL OPERATIONS</span><h1>{mode === "create" ? "Biến client brief thành proposal thuyết phục." : "Proposal workspace"}</h1></div><div className="top-metrics"><div><FileCheck2 size={17} aria-hidden/><span><strong>{completed}</strong> hoàn tất</span></div><div className={connected ? "connection online" : "connection"}><i/>{connected ? "API connected" : "Backend offline"}</div></div></header>
      {!connected && <div className="offline-banner" role="alert">Không kết nối được backend. Hãy kiểm tra FastAPI tại cổng 8000.</div>}
      {actionError && <div className="offline-banner" role="alert">{actionError}</div>}
      {mode === "create"
        ? <div className="create-layout"><ProposalForm userId={user.id} onCreated={onCreated}/>{workspace}</div>
        : workspace}
    </section>
  </main>;
}

function LoaderMark() {
  return <div className="loader-mark" role="status"><Layers3 size={28} aria-hidden/><span>Đang tải workspace…</span></div>;
}
