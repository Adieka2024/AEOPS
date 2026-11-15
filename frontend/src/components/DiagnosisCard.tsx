export function DiagnosisCard({ plugin, summary, healthy }: { plugin: string; summary: string; healthy: boolean }) {
  return (
    <div className="block">
      <span className="muted">{plugin} · {healthy ? "no problem found" : "problem found"}</span>
      <p>{summary}</p>
    </div>
  );
}
