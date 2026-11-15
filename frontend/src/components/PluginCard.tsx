import type { PluginInfo } from "../types";
import { CredentialForm } from "./CredentialForm";

interface Props {
  plugin: PluginInfo;
  isAdmin: boolean;
  onToggle: (name: string, enabled: boolean) => void;
  onSaveCredentials: (name: string, values: Record<string, string>) => Promise<void>;
}

export function PluginCard({ plugin: p, isAdmin, onToggle, onSaveCredentials }: Props) {
  return (
    <article className="block" aria-label={`plugin ${p.name}`}>
      <header className="row">
        <h3>{p.name}</h3>
        <label className="toggle">
          <input
            type="checkbox"
            role="switch"
            aria-label={`enable ${p.name}`}
            checked={p.enabled}
            disabled={!isAdmin}
            onChange={(e) => onToggle(p.name, e.target.checked)}
          />
          {p.enabled ? "enabled" : "disabled"}
        </label>
      </header>
      <p className="muted">v{p.version} · permissions: {p.permissions_requested.join(", ") || "-"}</p>
      {isAdmin && p.required_credentials.length > 0 && (
        <CredentialForm
          names={p.required_credentials}
          isSet={p.credentials_set}
          onSave={(v) => onSaveCredentials(p.name, v)}
        />
      )}
    </article>
  );
}
