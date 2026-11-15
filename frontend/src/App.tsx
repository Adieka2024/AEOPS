import { useEffect, useState } from "react";
import { auth } from "./api/client";
import { HistoryPage } from "./pages/HistoryPage";
import { LoginPage } from "./pages/LoginPage";
import { PluginsPage } from "./pages/PluginsPage";
import { SessionPage } from "./pages/SessionPage";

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
  const hash = useHash();
  useEffect(() => {
    const f = () => setAuthed(false);
    window.addEventListener("aeops-logout", f);
    return () => window.removeEventListener("aeops-logout", f);
  }, []);

  if (!authed) return <main><LoginPage onLogin={() => setAuthed(true)} /></main>;

  const [, page, id] = hash.split("/");
  return (
    <>
      <nav>
        <strong>AEOps</strong>
        <a href="#/session" className={page === "session" ? "on" : ""}>Session</a>
        <a href="#/plugins" className={page === "plugins" ? "on" : ""}>Plugins</a>
        <a href="#/history" className={page === "history" ? "on" : ""}>History</a>
        <button className="link" onClick={() => { auth.set(null, null); setAuthed(false); }}>Sign out</button>
      </nav>
      <main>
        {page === "plugins" ? <PluginsPage /> : page === "history" ? <HistoryPage /> : (
          <SessionPage threadId={id ?? null} onCreated={(t) => { location.hash = `#/session/${t}`; }} />
        )}
      </main>
    </>
  );
}
