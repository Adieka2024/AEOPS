let token: string | null = null;
try {
  token = localStorage.getItem("aeops_token");
} catch {
  /* storage unavailable */
}
let role: string | null = null;
try {
  role = localStorage.getItem("aeops_role");
} catch {
  /* storage unavailable */
}

export const auth = {
  get token() {
    return token;
  },
  get role() {
    return role;
  },
  set(t: string | null, r: string | null) {
    token = t;
    role = r;
    try {
      if (t) {
        localStorage.setItem("aeops_token", t);
        localStorage.setItem("aeops_role", r ?? "user");
      } else {
        localStorage.removeItem("aeops_token");
        localStorage.removeItem("aeops_role");
      }
    } catch {
      /* ignore */
    }
  },
};

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const res = await fetch(`/api${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(auth.token ? { Authorization: `Bearer ${auth.token}` } : {}),
      ...(init.headers ?? {}),
    },
  });
  if (res.status === 401 && auth.token) {
    auth.set(null, null);
    window.dispatchEvent(new Event("aeops-logout"));
  }
  if (!res.ok) {
    let detail = res.statusText;
    try {
      detail = (await res.json()).detail ?? detail;
    } catch {
      /* not json */
    }
    throw new ApiError(res.status, typeof detail === "string" ? detail : JSON.stringify(detail));
  }
  return (await res.json()) as T;
}
