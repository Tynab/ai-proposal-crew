import { ProposalInput } from "./types";

/**
 * The proposal form keeps an unsent draft in sessionStorage (this tab only), so a session
 * that expires mid-edit does not lose the text: it comes back after signing in again.
 * Signing out on purpose clears it.
 */
const PREFIX = "proposalops_draft:";

function storage(): Storage | null {
  try {
    return typeof window === "undefined" ? null : window.sessionStorage;
  } catch {
    return null;
  }
}

export function loadDraft(userId: string): Partial<ProposalInput> | null {
  const raw = storage()?.getItem(PREFIX + userId);
  if (!raw) return null;
  try {
    const value: unknown = JSON.parse(raw);
    if (!value || typeof value !== "object") return null;
    const draft: Partial<ProposalInput> = {};
    for (const [key, field] of Object.entries(value)) {
      if (typeof field === "string" || typeof field === "boolean") (draft as Record<string, unknown>)[key] = field;
    }
    return draft;
  } catch {
    return null;
  }
}

export function saveDraft(userId: string, draft: ProposalInput): void {
  try {
    storage()?.setItem(PREFIX + userId, JSON.stringify(draft));
  } catch {
    // Storage full or disabled: the draft just is not kept.
  }
}

export function clearDraft(userId: string): void {
  storage()?.removeItem(PREFIX + userId);
}
