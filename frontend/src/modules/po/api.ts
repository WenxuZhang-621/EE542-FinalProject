// Calls to the FastAPI layer (api/main.py). Next.js forwards /api/* to it in development.
import type { Email, FollowUpDraft, PlaybookRule, PurchaseOrder, Source, Supplier } from './data/sample';

export type OrdersResponse = { orders: PurchaseOrder[]; suppliers: Supplier[]; emails: Email[]; generatedAt: string };
export type OrderDetailResponse = {
    order: PurchaseOrder; supplier: Supplier; emails: Email[];
    extraction: Record<string, string | number | null> | null;
};
export type SyncResponse = {
    source: 'gmail' | 'samples' | 'gold';
    note: string;
    newEmails: number;
    poUpdates: number;
    exceptions: number;
    avgSeconds: number;
    changed: string[];
    matchedEmails?: number;
    syncedAt?: string;
    mailboxId?: string;
    mailbox?: string;
};
export type GmailStatus = { account: string; authorized: boolean; query: string };
export type SyncOptions = { since?: string; query?: string; mailboxId?: string };
export type Mailbox = {
    id: string; address: string; connected: boolean; authorized: boolean;
    lastSyncAt: string | null; lastError: string | null;
};
export type MailboxesResponse = { mailboxes: Mailbox[]; defaultMailboxId: string | null; query: string };
export type MailboxConnection = { sessionId: string; authorizationUrl: string; expiresIn: number };
export type ConnectionStatus = {
    status: 'pending' | 'processing' | 'connected' | 'cancelled' | 'expired' | 'error';
    mailboxId: string | null; error: string | null;
};
export type ImportedRow = { line: number; po_number: string; kind: string; error: string };
export type ImportResponse = { new: ImportedRow[]; tracked: ImportedRow[]; completed: ImportedRow[]; errors: ImportedRow[]; exceptions: number };
export type EvalRun = {
    label: string;
    time: string;
    model: string;
    /** where the model was served (recorded by extract/eval.py); null on runs older than M3 */
    base_url?: string | null;
    n_emails: number;
    n_gold_pos: number;
    missed: number;
    overall: number;
    m1_overall: number | null;
    avg_seconds: number;
    field_accuracy: Record<string, number>;
};
export type EvaluationSummary = {
    comparison_source: string;
    pricing: { gpu_hour: number; input_million: number; output_million: number; cached_million: number; api_source: string };
    comparison: {
        label: string; provider: 'gpu' | 'api'; model: string; emails: number;
        accuracy: number; seconds_per_email: number; per_minute: number;
        usd_per_thousand: number | null; cost_basis: string;
        tokens?: { input: number; output: number; cached: number; basis: string } | null;
    }[];
    exceptions: { model: string; emails: number; orders: number; detected: number; expected: number; false_alarms: number; recall: number | null; precision: number | null };
    buyer_ratings: { count: number; mean: number | null };
};
export type RuleDraft = { title: string; text: string; kinds: string[] };
export type RulePreview = { rules: RuleDraft[]; method: string; note: string };
export type ChatMessage = { role: 'user' | 'assistant'; content: string };
export type ChatResponse = { answer: string; toolsUsed: string[]; sources: Source[]; drafts: FollowUpDraft[] };
export type DemoInfo = { demo: boolean; waiting: number; note: string };
export type Health = { ok: boolean; llm_configured: boolean; llm_model: string; gmail_configured: boolean; orders: number };

async function call<T>(path: string, init?: RequestInit): Promise<T> {
    const res = await fetch(path, { cache: 'no-store', ...init });
    if (!res.ok) {
        let detail = res.statusText;
        try {
            detail = (await res.json()).detail ?? detail;
        } catch {
            /* not JSON */
        }
        throw new Error(detail);
    }
    return res.json() as Promise<T>;
}

export const api = {
    health: () => call<Health>('/api/health'),
    gmailStatus: () => call<GmailStatus>('/api/gmail/status'),
    mailboxes: () => call<MailboxesResponse>('/api/mailboxes'),
    connectMailbox: (mailboxId?: string) => call<MailboxConnection>('/api/mailboxes/connect', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ mailboxId }),
    }),
    mailboxConnection: (id: string) => call<ConnectionStatus>(`/api/mailboxes/connections/${encodeURIComponent(id)}`),
    cancelMailboxConnection: (id: string) => call<ConnectionStatus>(`/api/mailboxes/connections/${encodeURIComponent(id)}/cancel`, { method: 'POST' }),
    defaultMailbox: (id: string) => call<MailboxesResponse>(`/api/mailboxes/${encodeURIComponent(id)}/default`, { method: 'POST' }),
    disconnectMailbox: (id: string) => call<MailboxesResponse>(`/api/mailboxes/${encodeURIComponent(id)}/disconnect`, { method: 'POST' }),
    orders: () => call<OrdersResponse>('/api/orders'),
    orderDetail: (po: string) => call<OrderDetailResponse>('/api/orders/' + encodeURIComponent(po)),
    sync: (source: 'auto' | 'gmail' | 'samples' | 'gold' = 'auto', options: SyncOptions = {}) =>
        call<SyncResponse>('/api/sync', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ source, ...options }),
        }),
    importPoList: (file: File | Blob, name: string) => {
        const form = new FormData();
        form.append('file', file, name);
        return call<ImportResponse>('/api/po-list', { method: 'POST', body: form });
    },
    /** Ask the expediter clone; send the whole conversation, the backend keeps no chat state. */
    chat: (messages: ChatMessage[], buyerName?: string) =>
        call<ChatResponse>('/api/chat', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ messages, buyerName }),
        }),
    /** Built-in playbook rules, then the company rules users uploaded (with `enabled`). */
    playbook: () => call<{ rules: PlaybookRule[] }>('/api/playbook'),
    /** The text of a PDF or Word (.docx) policy, shown to the buyer before the preview. */
    policyFileText: (file: File) => {
        const form = new FormData();
        form.append('file', file, file.name);
        return call<{ text: string; filename: string }>('/api/playbook/file-text', { method: 'POST', body: form });
    },
    /** Split pasted text or a policy file's text into rules for review; nothing is saved. */
    previewRules: (text: string, filename?: string) =>
        call<RulePreview>('/api/playbook/preview', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ text, filename }),
        }),
    saveRules: (rules: RuleDraft[], source?: string, buyerName?: string) =>
        call<{ saved: PlaybookRule[] }>('/api/playbook/rules', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ rules, source, buyerName }),
        }),
    updateRule: (id: string, patch: Partial<RuleDraft> & { enabled?: boolean }) =>
        call<PlaybookRule>(`/api/playbook/rules/${encodeURIComponent(id)}`, {
            method: 'PATCH',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(patch),
        }),
    deleteRule: (id: string) =>
        call<{ ok: boolean }>(`/api/playbook/rules/${encodeURIComponent(id)}`, { method: 'DELETE' }),
    /** Follow-up drafts, newest first. */
    drafts: () => call<{ drafts: FollowUpDraft[] }>('/api/drafts'),
    /** Ask the clone to write a follow-up for a PO with an open exception. */
    createDraft: (po: string, buyerName?: string) =>
        call<FollowUpDraft>(`/api/orders/${encodeURIComponent(po)}/draft`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ buyerName }),
        }),
    /** Save the (edited) draft to Gmail drafts in the supplier's thread. Nothing is sent. */
    approveDraft: (id: string, body?: string) =>
        call<FollowUpDraft>(`/api/drafts/${encodeURIComponent(id)}/approve`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ body }),
        }),
    rejectDraft: (id: string) =>
        call<FollowUpDraft>(`/api/drafts/${encodeURIComponent(id)}/reject`, { method: 'POST' }),
    evalRuns: () => call<EvalRun[]>('/api/eval-runs'),
    evaluationSummary: () => call<EvaluationSummary>('/api/evaluation-summary'),
    reset: () => call<{ ok: boolean }>('/api/reset', { method: 'POST' }),
    /** Only the online demo backend (api/demo.py) answers; the local app returns 404. */
    demo: () => call<DemoInfo>('/api/demo'),
};
