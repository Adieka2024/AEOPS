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
        <strong>{p.kind === "revert" ? "Approve revert?" : "Approve action?"}</strong>
        <span className={`${styles.risk} ${styles[p.risk_level]}`}>risk: {p.risk_level}</span>
      </header>
      <p className={styles.desc}>{p.description}</p>
      <p>
        <span className={styles.label}>Reason</span> {p.reason}
      </p>
      <p>
        <span className={styles.label}>Plugin</span> {p.plugin}
        <span className={styles.label}> Touches</span> {p.resources.join(", ") || "-"}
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
