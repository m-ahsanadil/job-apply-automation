"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { api, ApiError, DEMO_MODE, tokenStore } from "@/lib/api";
import { Alert, Button, inputClass } from "@/components/ui";

export default function LoginPage() {
  const router = useRouter();
  const [phone, setPhone] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    setError("");
    try {
      const result = await api.login(phone.trim(), password);
      tokenStore.set(result.token);
      router.replace("/");
    } catch (e) {
      setError((e as ApiError).message);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-slate-50 px-4 dark:bg-slate-950">
      <div className="w-full max-w-sm">
        <div className="mb-8 text-center">
          <div className="text-xl font-bold tracking-tight">Job Apply</div>
          <div className="text-sm text-slate-500 dark:text-slate-400">resume-driven automation</div>
        </div>
        {DEMO_MODE ? (
          <form
            onSubmit={submit}
            className="space-y-4 rounded-xl border border-slate-200 bg-white p-6 shadow-sm dark:border-slate-800 dark:bg-slate-900"
          >
            <h1 className="text-lg font-semibold">Try the demo</h1>
            {error && <Alert tone="error">{error}</Alert>}
            <p className="text-sm text-slate-600 dark:text-slate-300">
              Explore the app as a fictional candidate with sample jobs, matches and cover letters. No
              account or password needed.
            </p>
            <Button type="submit" disabled={loading}>
              {loading ? "Opening…" : "Enter demo"}
            </Button>
          </form>
        ) : (
        <form
          onSubmit={submit}
          className="space-y-4 rounded-xl border border-slate-200 bg-white p-6 shadow-sm dark:border-slate-800 dark:bg-slate-900"
        >
          <h1 className="text-lg font-semibold">Sign in</h1>
          {error && <Alert tone="error">{error}</Alert>}
          <label className="block">
            <span className="mb-1 block text-xs font-medium text-slate-500 dark:text-slate-400">Phone number</span>
            <input
              value={phone}
              onChange={(e) => setPhone(e.target.value)}
              autoFocus
              className={inputClass}
              placeholder="+923..."
            />
          </label>
          <label className="block">
            <span className="mb-1 block text-xs font-medium text-slate-500 dark:text-slate-400">Password</span>
            <input
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className={inputClass}
            />
          </label>
          <Button type="submit" disabled={loading || !phone || !password}>
            {loading ? "Signing in…" : "Sign in"}
          </Button>
          <p className="text-xs text-slate-400">
            Accounts are created by an admin — there's no self-signup. Ask whoever set up this
            tool for your phone number + password.
          </p>
        </form>
        )}
      </div>
    </div>
  );
}
