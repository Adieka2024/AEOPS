import { useState } from "react";

interface Props {
  names: string[];
  isSet: string[];
  onSave: (values: Record<string, string>) => Promise<void>;
}

/** Shows only names and a set/unset chip. Values are write-only and cleared after save. */
export function CredentialForm({ names, isSet, onSave }: Props) {
  const [values, setValues] = useState<Record<string, string>>({});
  const [saving, setSaving] = useState(false);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    const filled = Object.fromEntries(Object.entries(values).filter(([, v]) => v));
    if (!Object.keys(filled).length) return;
    setSaving(true);
    try {
      await onSave(filled);
      setValues({});
    } finally {
      setSaving(false);
    }
  };

  return (
    <form onSubmit={submit} aria-label="credentials">
      {names.map((n) => (
        <label key={n} className="field">
          <span>
            {n} <em className={isSet.includes(n) ? "ok" : "muted"}>{isSet.includes(n) ? "set" : "not set"}</em>
          </span>
          <input
            className="plain"
            type="password"
            autoComplete="off"
            aria-label={n}
            placeholder={isSet.includes(n) ? "•••••• (enter to replace)" : ""}
            value={values[n] ?? ""}
            onChange={(e) => setValues({ ...values, [n]: e.target.value })}
          />
        </label>
      ))}
      <button className="btn primary" type="submit" disabled={saving}>Save credentials</button>
    </form>
  );
}
