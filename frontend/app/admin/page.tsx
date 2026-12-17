"use client";

import { useCallback, useEffect, useState } from "react";
import { api, ApiError, AuthUser } from "@/lib/api";
import { Alert, Badge, Button, Card, Field, inputClass } from "@/components/ui";
import { useAuth } from "@/lib/auth-context";

export default function AdminPage() {
  const { user: currentUser } = useAuth();
  const [users, setUsers] = useState<AuthUser[]>([]);
  const [error, setError] = useState("");
  const [revealedPassword, setRevealedPassword] = useState<{ phone: string; password: string } | null>(null);

  const [phone, setPhone] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [role, setRole] = useState("user");
  const [creating, setCreating] = useState(false);

  const refresh = useCallback(() => {
    api.adminListUsers().then(setUsers).catch((e: ApiError) => setError(e.message));
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  const createUser = async (e: React.FormEvent) => {
    e.preventDefault();
    setCreating(true);
    setError("");
    try {
      const result = await api.adminCreateUser(phone.trim(), displayName.trim(), role);
      setRevealedPassword({ phone: result.user.phone, password: result.password });
      setPhone("");
      setDisplayName("");
      setRole("user");
      refresh();
    } catch (e) {
      setError((e as ApiError).message);
    } finally {
      setCreating(false);
    }
  };

  const resetPassword = async (id: number, phone: string) => {
    setError("");
    try {
      const result = await api.adminResetPassword(id);
      setRevealedPassword({ phone, password: result.password });
    } catch (e) {
      setError((e as ApiError).message);
    }
  };

  const deleteUser = async (id: number, phone: string) => {
    if (!confirm(`Delete user "${phone}"? Their profiles, jobs, applications and files are deleted too.`)) return;
    setError("");
    try {
      await api.adminDeleteUser(id);
      refresh();
    } catch (e) {
      setError((e as ApiError).message);
    }
  };

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      <header>
        <h1 className="text-2xl font-bold tracking-tight">Admin</h1>
        <p className="text-sm text-slate-500 dark:text-slate-400">
          Create accounts for other people. There's no self-signup — you generate a password here
          and share it with them.
        </p>
      </header>

      {error && <Alert tone="error">{error}</Alert>}
      {revealedPassword && (
        <Alert tone="ok">
          <div className="flex items-center justify-between gap-4">
            <span>
              Password for <b>{revealedPassword.phone}</b>:{" "}
              <code className="rounded bg-black/10 px-2 py-0.5 font-mono dark:bg-white/10">
                {revealedPassword.password}
              </code>{" "}
              — share this now, it won&apos;t be shown again.
            </span>
            <button onClick={() => setRevealedPassword(null)} className="text-xs underline">
              dismiss
            </button>
          </div>
        </Alert>
      )}

      <Card title="Create user">
        <form onSubmit={createUser} className="flex flex-wrap items-end gap-3">
          <Field label="Phone number">
            <input value={phone} onChange={(e) => setPhone(e.target.value)} className={inputClass} placeholder="+923..." />
          </Field>
          <Field label="Display name (optional)">
            <input value={displayName} onChange={(e) => setDisplayName(e.target.value)} className={inputClass} />
          </Field>
          <Field label="Role">
            <select value={role} onChange={(e) => setRole(e.target.value)} className={inputClass}>
              <option value="user">user</option>
              <option value="admin">admin</option>
            </select>
          </Field>
          <Button type="submit" disabled={creating || !phone.trim()}>
            {creating ? "Creating…" : "Create + generate password"}
          </Button>
        </form>
      </Card>

      <Card title={`Users (${users.length})`}>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[40rem] text-left text-sm">
            <thead>
              <tr className="border-b border-slate-200 text-xs uppercase tracking-wide text-slate-500 dark:border-slate-800 dark:text-slate-400">
                <th className="py-2 pr-4">Phone</th>
                <th className="py-2 pr-4">Name</th>
                <th className="py-2 pr-4">Role</th>
                <th className="py-2 pr-4">Created</th>
                <th className="py-2 pr-4">Actions</th>
              </tr>
            </thead>
            <tbody>
              {users.map((u) => (
                <tr key={u.id} className="border-b border-slate-100 dark:border-slate-900">
                  <td className="py-2 pr-4 font-medium">{u.phone}</td>
                  <td className="py-2 pr-4 text-slate-600 dark:text-slate-300">{u.display_name || "—"}</td>
                  <td className="py-2 pr-4">
                    <Badge tone={u.role === "admin" ? "indigo" : "slate"}>{u.role}</Badge>
                  </td>
                  <td className="py-2 pr-4 text-slate-500 dark:text-slate-400">
                    {new Date(u.created_at).toLocaleDateString()}
                  </td>
                  <td className="py-2 pr-4">
                    <div className="flex gap-3">
                      <button
                        onClick={() => resetPassword(u.id, u.phone)}
                        className="text-xs text-indigo-600 hover:underline dark:text-indigo-400"
                      >
                        Reset password
                      </button>
                      {u.id !== currentUser?.id && (
                        <button
                          onClick={() => deleteUser(u.id, u.phone)}
                          className="text-xs text-red-600 hover:underline dark:text-red-400"
                        >
                          Delete
                        </button>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}
