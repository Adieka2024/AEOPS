import { useState } from "react";
import { api, auth } from "../api/client";

export function LoginPage({ onLogin }: { onLogin: () => void }) {
  const [username, setU] = useState("");
  const [password, setP] = useState("");
  const [err, setErr] = useState("");

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      const r = await api<{ token: string; role: string }>("/auth/login", {
        method: "POST",
        body: JSON.stringify({ username, password }),
      });
      auth.set(r.token, r.role);
      onLogin();
    } catch {
      setErr("Wrong username or password");
    }
  };

  return (
    <form className="block login" onSubmit={submit} aria-label="login">
      <h2>Sign in to AEOps</h2>
      <label className="field">Username<input className="plain" value={username} onChange={(e) => setU(e.target.value)} autoFocus /></label>
      <label className="field">Password<input className="plain" type="password" value={password} onChange={(e) => setP(e.target.value)} /></label>
      {err && <p role="alert" className="bad">{err}</p>}
      <button className="btn primary" type="submit">Sign in</button>
    </form>
  );
}
