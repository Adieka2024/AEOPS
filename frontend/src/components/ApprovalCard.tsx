import type { ApprovalPayload } from "../types";
import { DiffView } from "./DiffView";
import styles from "./ApprovalCard.module.css";

interface Props {
  payload: ApprovalPayload;
  busy?: boolean;
  onDecide: (decision: "approve" | "reject") => void;
}

/** Approve and Reject only. There is deliberately no auto-approve option anywhere. */
export function ApprovalCard({ payload: p, busy = false, onDecide }: Props) {
  return (
    <section className={styles.card} aria-label="approval request" role="region">
      <header className={styles.head}>
        <strong>{p.kind === "revert" ? "Approve this revert?" : "Approve this action?"}</strong>
        <span className={`${styles.risk} ${styles[p.risk_level]}`}>risk: {p.risk_level}</span>
      </header>
      <p className={styles.desc}>{p.description}</p>
      <p>
        <span className={styles.label}>Why</span> {p.reason}
      </p>
      <p>
        <span className={styles.label}>Plugin</span> {p.plugin}
        <span className={styles.label}> Touches</span> {p.resources.join(", ") || "-"}
        {p.expires_at && (
          <span className={styles.label}> Expires</span>
        )}
        {p.expires_at && new Date(p.expires_at).toLocaleTimeString()}
      </p>
      <p className={p.revertible ? styles.undo : styles.noundo}>
        {p.revertible ? "Can be undone (revert stored)" : "Cannot be undone (not_revertible)"}
      </p>
      <DiffView text={p.diff_or_command} />
      <div className={styles.actions}>
        <button className={styles.approve} disabled={busy} onClick={() => onDecide("approve")}>
          Approve
        </button>
        <button className={styles.reject} disabled={busy} onClick={() => onDecide("reject")}>
          Reject
        </button>
      </div>
    </section>
  );
}
