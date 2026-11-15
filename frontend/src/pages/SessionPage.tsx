import { useCallback, useEffect, useState } from "react";
import { api } from "../api/client";
import { useSessionEvents } from "../api/ws";
import { ApprovalCard } from "../components/ApprovalCard";
import { MessageList } from "../components/MessageList";
import type { ApprovalPayload, SessionDetail } from "../types";

export function SessionPage({ threadId, onCreated }: { threadId: string | null; onCreated: (id: string) => void }) {
  const [detail, setDetail] = useState<SessionDetail | null>(null);
  const [text, setText] = useState("");
  const [repo, setRepo] = useState("");
  const [ci, setCi] = useState("");
  const [deliver, setDeliver] = useState("");
  const [prRepo, setPrRepo] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [firstMessage, setFirstMessage] = useState<{ id: string; text: string } | null>(null);

  const refresh = useCallback(async () => {
    if (!threadId) return;
    try {
      setDetail(await api<SessionDetail>(`/sessions/${threadId}`));
    } catch (e) {
      setError(String(e));
    }
  }, [threadId]);

  const { events, connected } = useSessionEvents(threadId, refresh);
  useEffect(() => {
    setDetail(null);
    setError("");
    refresh();
  }, [threadId, refresh]);

  const pendingAll = detail?.pending_interrupts ?? (detail?.pending_interrupt ? [detail.pending_interrupt] : []);
  const approvals = pendingAll.filter((i): i is ApprovalPayload => i.type === "approval_required");
  const status = detail?.session.status;

  const buildTarget = () => {
    const t: Record<string, string> = {};
    if (repo) t.repo = repo;
    if (ci) t[/^https?:/.test(ci) ? "ci_run" : "ci_log"] = ci;
    if (deliver) t.deliver = deliver;
    if (deliver === "pr" && prRepo) t.pr_repo = prRepo;
    return Object.keys(t).length ? t : null;
  };

  const send = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!text.trim()) return;
    setBusy(true);
    setError("");
    try {
      if (!threadId) {
        const r = await api<{ thread_id: string }>("/sessions", {
          method: "POST",
          body: JSON.stringify({ message: text, target: buildTarget() }),
        });
        setFirstMessage({ id: r.thread_id, text });
        onCreated(r.thread_id);
      } else {
        await api(`/sessions/${threadId}/messages`, { method: "POST", body: JSON.stringify({ message: text }) });
      }
      setText("");
    } catch (err) {
      setError(String(err));
    } finally {
      setBusy(false);
    }
  };

  const decide = async (card: ApprovalPayload, decision: "approve" | "reject", confirm?: string) => {
    setBusy(true);
    setError("");
    try {
      await api(`/sessions/${threadId}/decisions`, {
        method: "POST",
        body: JSON.stringify({ action_id: card.action_id, kind: card.kind, decision, confirm }),
      });
    } catch (err) {
      setError(String(err));
    } finally {
      setBusy(false);
      refresh();
    }
  };

  const waitingFollowup = pendingAll.some((i) => i.type === "followup_required");
  const canType = !threadId || waitingFollowup;

  return (
    <>
      <div className="col">
        {!threadId && (
          <div className="empty">
            What needs fixing?
            <p>Describe a problem. Nothing changes until you approve the exact action.</p>
          </div>
        )}
        {threadId && (
          <p className="muted">
            Session {threadId.slice(0, 8)} · {status ? status.replace("_", " ") : "loading"} ·{" "}
            {connected ? "live" : "reconnecting"}
          </p>
        )}
        <MessageList userMessage={firstMessage?.id === threadId ? firstMessage.text : null} events={events} />
        {approvals.map((card) => (
          <div className="pinned" key={card.action_id + card.kind}>
            <ApprovalCard payload={card} busy={busy} onDecide={(d, c) => decide(card, d, c)} />
          </div>
        ))}
        {error && <p role="alert" className="bad">{error}</p>}
      </div>
      <div className="composer-wrap">
        <form className="composer" onSubmit={send}>
          {!threadId && (
            <details className="options">
              <summary className="muted">Options</summary>
              <input className="repo" aria-label="CI run URL or log file" placeholder="CI run URL or log file (CI problems)" value={ci} onChange={(e) => setCi(e.target.value)} />
              <label className="muted">
                Deliver the fix as{" "}
                <select aria-label="deliver" value={deliver} onChange={(e) => setDeliver(e.target.value)}>
                  <option value="">patch file only</option>
                  <option value="branch">local branch</option>
                  <option value="pr">draft pull request</option>
                </select>
              </label>
              {deliver === "pr" && (
                <input className="repo" aria-label="pull request repository" placeholder="owner/repo to open the draft PR on" value={prRepo} onChange={(e) => setPrRepo(e.target.value)} />
              )}
            </details>
          )}
          {!threadId && (
            <input className="repo" aria-label="repository path" placeholder="Repository path (GitHub problems only)" value={repo} onChange={(e) => setRepo(e.target.value)} />
          )}
          <div className="row">
            <input
              aria-label="message"
              placeholder={!threadId ? "Describe the problem" : waitingFollowup ? "Reply “fix it” to continue" : "Waiting for the run"}
              value={text}
              disabled={!canType || busy}
              onChange={(e) => setText(e.target.value)}
            />
            <button className="send" type="submit" disabled={!canType || busy} aria-label="Send">↑</button>
          </div>
        </form>
      </div>
    </>
  );
}
