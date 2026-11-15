import styles from "./DiffView.module.css";

export function DiffView({ text }: { text: string }) {
  const lines = text.split("\n");
  return (
    <pre className={styles.diff} aria-label="proposed change">
      {lines.map((l, i) => {
        const cls = l.startsWith("+") && !l.startsWith("+++") ? styles.add : l.startsWith("-") && !l.startsWith("---") ? styles.del : "";
        return (
          <span key={i} className={cls}>
            {l + "\n"}
          </span>
        );
      })}
    </pre>
  );
}
