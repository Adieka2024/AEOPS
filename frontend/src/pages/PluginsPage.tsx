import { useCallback, useEffect, useState } from "react";
import { api, auth } from "../api/client";
import { PluginCard } from "../components/PluginCard";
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

  const toggle = async (name: string, on: boolean) => {
    await api(`/plugins/${name}/${on ? "enable" : "disable"}`, { method: "POST" });
    load();
  };
  const saveCreds = async (name: string, values: Record<string, string>) => {
    await api(`/plugins/${name}/credentials`, { method: "PUT", body: JSON.stringify(values) });
    load();
  };

  return (
    <div className="col"><h2>Plugins</h2>
      {error && <p role="alert" className="bad">{error}</p>}
      {plugins.map((p) => (
        <PluginCard key={p.name} plugin={p} isAdmin={auth.role === "admin"} onToggle={toggle} onSaveCredentials={saveCreds} />
      ))}
    </div>
  );
}
