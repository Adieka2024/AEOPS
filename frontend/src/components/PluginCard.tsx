import { useState } from "react";
import type { PluginInfo } from "../types";
import { CredentialForm } from "./CredentialForm";

export type PluginAction = "install" | "validate" | "enable" | "disable";

interface Props {
  plugin: PluginInfo;
  isAdmin: boolean;
  onAction: (name: string, action: PluginAction) => void;
  onSaveCredentials: (name: string, values: Record<string, string>) => Promise<void>;
  onSavePermissions: (name: string, granted: string[]) => void;
}

const LABEL: Record<string, string> = {
  available: "available",
  needs_credentials: "needs credentials",
  needs_permissions: "needs permissions",
  needs_validation: "needs validation",
  ready: "ready",
  active: "active",
};

export function PluginCard({ plugin: p, isAdmin, onAction, onSaveCredentials, onSavePermissions }: Props) {
  const [picked, setPicked] = useState<string[] | null>(null);
  const granted = picked ?? p.granted_permissions;
  const toggle = (perm: string) =>
    setPicked(granted.includes(perm) ? granted.filter((x) => x !== perm) : [...granted, perm]);

  return (
    <article className="block" aria-label={`plugin ${p.name}`}>
      <header className="row">
        <h3>{p.name}</h3>
        <span className={`chip status-${p.status}`}>{LABEL[p.status]}</span>
      </header>
      {p.description && <p className="muted">{p.description}</p>}
      <p className="muted">v{p.version}</p>

      {p.tools.length > 0 && (
        <details>
          <summary className="muted">{p.tools.length} tools</summary>
          <ul className="tools">
            {p.tools.map((t) => (
              <li key={t.name}>
                <code>{t.name}</code> {t.description} <span className="muted">[{t.permission}]</span>
                {t.mutating && " (changes things)"}
              </li>
            ))}
          </ul>
        </details>
      )}

      {isAdmin && p.status === "available" && (
        <button className="btn primary" onClick={() => onAction(p.name, "install")}>Install</button>
      )}

      {isAdmin && p.installed && (
        <>
          {(p.required_credentials.length > 0 || p.optional_credentials.length > 0) && (
            <CredentialForm
              names={[...p.required_credentials, ...p.optional_credentials]}
              isSet={p.credentials_set}
              onSave={(v) => onSaveCredentials(p.name, v)}
            />
          )}
          {p.permissions_requested.length > 0 && (
            <fieldset className="perms">
              <legend className="muted">Grant permissions (limits what AEOps will run)</legend>
              {p.permissions_requested.map((perm) => (
                <label key={perm} className="toggle">
                  <input type="checkbox" checked={granted.includes(perm)} onChange={() => toggle(perm)} />
                  <code>{perm}</code>
                </label>
              ))}
            </fieldset>
          )}
          <div className="row actions">
            <button className="btn" onClick={() => onSavePermissions(p.name, granted)}>Save permissions</button>
            <button className="btn" onClick={() => onAction(p.name, "validate")}>Validate connection</button>
            {p.status === "active" ? (
              <button className="btn" onClick={() => onAction(p.name, "disable")}>Deactivate</button>
            ) : (
              <button className="btn primary" disabled={p.status !== "ready"} onClick={() => onAction(p.name, "enable")}>
                Activate
              </button>
            )}
          </div>
          {p.validation_detail && p.status === "needs_validation" && (
            <p className="bad" role="status">Validation failed: {p.validation_detail}</p>
          )}
          {p.validation_detail && p.status !== "needs_validation" && (
            <p className="muted">Validated: {p.validation_detail}</p>
          )}
        </>
      )}
    </article>
  );
}
