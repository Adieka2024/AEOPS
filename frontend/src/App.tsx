import { useEffect, useState } from "react";
import { api, auth } from "./api/client";
import { HistoryPage } from "./pages/HistoryPage";
import { LoginPage } from "./pages/LoginPage";
import { PluginsPage } from "./pages/PluginsPage";
import { SessionPage } from "./pages/SessionPage";
import type { SessionSummary } from "./types";

function useHash() {
  const [h, setH] = useState(location.hash || "#/session");
  useEffect(() => {
    const f = () => setH(location.hash || "#/session");
    window.addEventListener("hashchange", f);
    return () => window.removeEventListener("hashchange", f);
  }, []);
  return h;
}

export default function App() {
  const [authed, setAuthed] = useState(!!auth.token);
  const [sessions, setSessions] = useState<SessionSummary[]>([]);
  const hash = useHash();
  useEffect(() => {
    const f = () => setAuthed(false);
    window.addEventListener("aeops-logout", f);
    return () => window.removeEventListener("aeops-logout", f);
  }, []);
  useEffect(() => {
    if (authed) api<SessionSummary[]>("/sessions").then(setSessions).catch(() => setSessions([]));
  }, [authed, hash]);

  if (!authed) return <LoginPage onLogin={() => setAuthed(true)} />;

  const [, page, id] = hash.split("/");
  return (
    <div className="shell">
      <aside className="side">
        <div className="brand">AEOps</div>
        <a href="#/session" className={page === "session" && !id ? "on" : ""}>New session</a>
        <a href="#/plugins" className={page === "plugins" ? "on" : ""}>Plugins</a>
        <a href="#/history" className={page === "history" ? "on" : ""}>History</a>
        <div className="label">Recent</div>
        <div className="sessions">
          {sessions.slice(0, 20).map((s) => (
            <a key={s.thread_id} href={`#/session/${s.thread_id}`} className={id === s.thread_id ? "on" : ""}>
              {new Date(s.created_at + "Z").toLocaleDateString()} · {s.status.replace("_", " ")}
            </a>
          ))}
        </div>
        <div className="spacer" />
        <button className="link" onClick={() => { auth.set(null, null); setAuthed(false); }}>Sign out</button>
      </aside>
      <main className="main">
        {page === "plugins" ? <PluginsPage /> : page === "history" ? <HistoryPage /> : (
          <SessionPage threadId={id ?? null} onCreated={(t) => { location.hash = `#/session/${t}`; }} />
        )}
      </main>
    </div>
  );
}
