import type { WsEvent } from "../types";
import { DiagnosisCard } from "./DiagnosisCard";

const LABEL: Record<string, string> = {
  routed: "Routed",
  knowledge: "Recalled fixes",
  executed: "Executed",
  verified: "Verified",
  reverted: "Reverted",
  error: "Error",
  closed: "Run finished",
};

export function MessageList({ userMessage, events }: { userMessage: string | null; events: WsEvent[] }) {
  return (
    <ol className="timeline" aria-label="events">
      {userMessage && <li className="msg user">{userMessage}</li>}
      {events.map((e) => {
        const d = e.data as Record<string, any>;
        if (e.type === "diagnosis")
          return (
            <li key={e.seq}>
              <DiagnosisCard plugin={d.plugin} summary={d.summary} healthy={d.healthy} />
            </li>
          );
        if (e.type === "reply") return <li key={e.seq} className="msg">{d.text}</li>;
        if (e.type === "followup_required") return <li key={e.seq} className="msg">{d.question}</li>;
        if (e.type === "approval_required")
          return <li key={e.seq} className="msg muted">Approval requested: {d.description}</li>;
        let detail = "";
        if (e.type === "routed") detail = d.missing_plugins ? `missing: ${d.missing_plugins.join(", ")}` : `plugins: ${(d.plugins ?? []).join(", ")} (${d.mode})`;
        if (e.type === "executed") detail = d.ok ? "ok" : "failed";
        if (e.type === "verified") detail = d.passed ? "passed" : `failed ${d.detail ?? ""}`;
        if (e.type === "error") detail = String(d.message);
        return (
          <li key={e.seq} className="msg muted">
            {LABEL[e.type] ?? e.type}{detail ? `: ${detail}` : ""}
          </li>
        );
      })}
    </ol>
  );
}
