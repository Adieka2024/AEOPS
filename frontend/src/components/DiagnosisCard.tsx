export function DiagnosisCard({ plugin, summary, healthy }: { plugin: string; summary: string; healthy: boolean }) {
  return (
    <div className="card diagnosis">
      <strong>{plugin}</strong> {healthy ? "✓ healthy" : "⚠ problem found"}
      <p>{summary}</p>
    </div>
  );
}
