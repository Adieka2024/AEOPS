import { useEffect, useState } from "react";
import { api } from "../api/client";
import { AuditTable } from "../components/AuditTable";
import type { AuditRow, SessionSummary } from "../types";

export function HistoryPage() {
  const [sessions, setSessions] = useState<SessionSummary[]>([]);
  const [open, setOpen] = useState<string | null>(null);
  const [rows, setRows] = useState<AuditRow[]>([]);

  useEffect(() => {
    api<SessionSummary[]>("/sessions").then(setSessions).catch(() => setSessions([]));
  }, []);
  useEffect(() => {
    if (open) api<AuditRow[]>(`/audit?thread_id=${open}`).then(setRows).catch(() => setRows([]));
  }, [open]);

  return (
    <div className="col"><h2>History</h2>
      {sessions.length === 0 && <p className="muted">No sessions yet.</p>}
      {sessions.map((s) => (
        <div className="block" key={s.thread_id}>
          <button className="link" onClick={() => setOpen(open === s.thread_id ? null : s.thread_id)}>
            {new Date(s.created_at + "Z").toLocaleString()} · {s.thread_id.slice(0, 8)}
          </button>
          <span className={`chip ${s.status}`}>{s.status}</span>
          {open === s.thread_id && (
            <>
              <AuditTable rows={rows} />
              <a href={`#/session/${s.thread_id}`}>Open session</a>
            </>
          )}
        </div>
      ))}
    </div>
  );
}
