import type { AuditRow } from "../types";

export function AuditTable({ rows }: { rows: AuditRow[] }) {
  if (!rows.length) return <p className="muted">No audit rows.</p>;
  return (
    <div className="scroll">
      <table aria-label="audit log">
        <thead>
          <tr><th>Time</th><th>Event</th><th>Detail</th></tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.log_id}>
              <td>{new Date(r.ts + "Z").toLocaleTimeString()}</td>
              <td>{r.event}</td>
              <td><code>{JSON.stringify(r.detail)}</code></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
