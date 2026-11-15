import { useCallback, useEffect, useState } from "react";
import { api, auth } from "../api/client";
import { PluginCard, type PluginAction } from "../components/PluginCard";
import type { PluginInfo } from "../types";

export function PluginsPage() {
  const [plugins, setPlugins] = useState<PluginInfo[]>([]);
  const [error, setError] = useState("");
  const load = useCallback(async () => {
    try {
      setPlugins(await api<PluginInfo[]>("/plugins"));
    } catch (e) {
      setError(String(e));
    }
  }, []);
  useEffect(() => {
    load();
  }, [load]);

  const guard = async (fn: () => Promise<unknown>) => {
    setError("");
    try {
      await fn();
    } catch (e) {
      setError(String(e));
    }
    load();
  };
  const act = (name: string, action: PluginAction) => guard(() => api(`/plugins/${name}/${action}`, { method: "POST" }));
  const saveCreds = (name: string, values: Record<string, string>) =>
    guard(() => api(`/plugins/${name}/credentials`, { method: "PUT", body: JSON.stringify(values) }));
  const savePerms = (name: string, granted: string[]) =>
    guard(() => api(`/plugins/${name}/permissions`, { method: "PUT", body: JSON.stringify({ granted }) }));

  return (
    <div className="col">
      <h2>Plugins</h2>
      <p className="muted">A plugin has no capability until it is installed, given credentials, granted permissions, validated and activated.</p>
      {error && <p role="alert" className="bad">{error}</p>}
      {plugins.map((p) => (
        <PluginCard
          key={p.name}
          plugin={p}
          isAdmin={auth.role === "admin"}
          onAction={act}
          onSaveCredentials={saveCreds}
          onSavePermissions={savePerms}
        />
      ))}
    </div>
  );
}
