"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { api, ApiError, DashboardStats, Profile } from "@/lib/api";
import { Alert, Badge, Button, Card } from "@/components/ui";

const CATEGORY_LABEL: Record<string, string> = {
  remote_intl: "Remote (Intl)",
  karachi: "Karachi",
  saudi: "Saudi Arabia",
  other_intl: "Other Intl",
};

export default function Home() {
  const [active, setActive] = useState<Profile | null>(null);
  const [stats, setStats] = useState<DashboardStats | null>(null);
  const [health, setHealth] = useState<{ anthropic_configured: boolean; ollama_url: string } | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [noProfile, setNoProfile] = useState(false);
  const [scraping, setScraping] = useState(false);
  const [togglingScheduler, setTogglingScheduler] = useState(false);

  const refresh = useCallback(() => {
    api
      .getActiveProfile()
      .then((p) => {
        setActive(p);
        setNoProfile(false);
        api.getStats().then(setStats).catch(() => {});
      })
      .catch((e: ApiError) => {
        if (e.status === 404) setNoProfile(true);
        else if (e.status !== 0) setError(e.message);
      });
  }, []);

  useEffect(() => {
    api
      .health()
      .then((h) => setHealth(h.ai))
      .catch((e: ApiError) => setError(e.message));
    refresh();
  }, [refresh]);

  const flash = (msg: string) => {
    setNotice(msg);
    setTimeout(() => setNotice(""), 6000);
  };

  const runScrape = async () => {
    setScraping(true);
    setError("");
    try {
      const result = await api.runScrape();
      flash(
        `Scrape done — found ${result.total_found}, added ${result.new_jobs} new jobs, ${result.duplicates} duplicates skipped.`
      );
      refresh();
    } catch (e) {
      setError((e as ApiError).message);
    } finally {
      setScraping(false);
    }
  };

  const toggleScheduler = async () => {
    if (!active) return;
    setTogglingScheduler(true);
    setError("");
    try {
      const nextEnabled = !active.settings.scheduler_enabled;
      const updated = await api.updateProfile(active.id, {
        settings: { ...active.settings, scheduler_enabled: nextEnabled },
      });
      setActive(updated);
      flash(
        nextEnabled
          ? `Daily auto-scrape enabled — runs at ${String(updated.settings.scrape_hour).padStart(2, "0")}:${String(
              updated.settings.scrape_minute
            ).padStart(2, "0")}.`
          : "Daily auto-scrape disabled."
      );
      refresh();
    } catch (e) {
      setError((e as ApiError).message);
    } finally {
      setTogglingScheduler(false);
    }
  };

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <header>
        <h1 className="text-2xl font-bold tracking-tight">Dashboard</h1>
        <p className="text-sm text-slate-500 dark:text-slate-400">
          Everything runs against the active profile below.
        </p>
      </header>

      {error && <Alert tone="error">{error}</Alert>}
      {notice && <Alert tone="ok">{notice}</Alert>}

      <Card title="Active profile">
        {active ? (
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div>
              <div className="flex items-center gap-2 text-lg font-semibold">
                {active.name}
                <Badge tone="green">active</Badge>
                {active.status === "draft" && <Badge tone="amber">needs review</Badge>}
              </div>
              <div className="mt-1 text-sm text-slate-500 dark:text-slate-400">
                {active.profile.detected_field || "field not detected"} ·{" "}
                {active.profile.seniority || "?"} · {active.profile.search_keywords.length}{" "}
                search keywords
              </div>
            </div>
            <div className="flex flex-wrap gap-2">
              <Button onClick={runScrape} disabled={scraping || active.status !== "confirmed"}>
                {scraping ? "Scraping…" : "Run scraper now"}
              </Button>
              <Link
                href="/profiles"
                className="rounded-lg border border-slate-300 px-3.5 py-2 text-sm font-medium hover:bg-slate-100 dark:border-slate-700 dark:hover:bg-slate-800"
              >
                Manage profiles
              </Link>
            </div>
          </div>
        ) : noProfile ? (
          <div className="flex flex-wrap items-center justify-between gap-4">
            <p className="text-sm text-slate-500 dark:text-slate-400">
              No profile yet. Upload a resume to get started — the tool targets itself
              entirely from the resume.
            </p>
            <Link
              href="/profiles"
              className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-500"
            >
              Upload resume
            </Link>
          </div>
        ) : (
          <p className="text-sm text-slate-400">Loading…</p>
        )}
        {active && active.status !== "confirmed" && (
          <p className="mt-3 text-xs text-amber-600 dark:text-amber-400">
            Review and save this profile on the Profiles page before scraping.
          </p>
        )}
      </Card>

      {active && (
        <Card>
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div>
              <div className="text-sm font-medium">Daily auto-scrape</div>
              <div className="text-xs text-slate-500 dark:text-slate-400">
                {active.settings.scheduler_enabled
                  ? `Runs automatically at ${String(active.settings.scrape_hour).padStart(2, "0")}:${String(
                      active.settings.scrape_minute
                    ).padStart(2, "0")} daily`
                  : "Off — scrape manually or enable a daily schedule"}{" "}
                · <Link href="/settings" className="text-indigo-600 hover:underline dark:text-indigo-400">
                  change time
                </Link>
              </div>
            </div>
            <button
              onClick={toggleScheduler}
              disabled={togglingScheduler}
              className={`relative h-7 w-12 rounded-full transition-colors disabled:opacity-50 ${
                active.settings.scheduler_enabled ? "bg-indigo-600" : "bg-slate-300 dark:bg-slate-700"
              }`}
              aria-label="Toggle daily auto-scrape"
            >
              <span
                className={`absolute top-1 h-5 w-5 rounded-full bg-white transition-transform ${
                  active.settings.scheduler_enabled ? "translate-x-6" : "translate-x-1"
                }`}
              />
            </button>
          </div>
        </Card>
      )}

      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        {[
          { label: "Scraped today", value: stats ? String(stats.scraped_today) : "—" },
          { label: "Shortlisted", value: stats ? String(stats.shortlisted) : "—" },
          { label: "Applied this week", value: stats ? String(stats.applied_this_week) : "—" },
          {
            label: "Applied today / limit",
            value: stats ? `${stats.applied_today} / ${stats.daily_apply_limit}` : "—",
          },
        ].map((s) => (
          <Card key={s.label}>
            <div className="text-2xl font-bold">{s.value}</div>
            <div className="text-xs text-slate-500 dark:text-slate-400">{s.label}</div>
          </Card>
        ))}
      </div>

      {stats && Object.values(stats.by_category).some((v) => v > 0) && (
        <Card title="Scraped today by category">
          <div className="flex flex-wrap gap-3">
            {Object.entries(stats.by_category).map(([cat, count]) => (
              <div key={cat} className="flex items-center gap-2 text-sm">
                <Badge tone="indigo">{CATEGORY_LABEL[cat] ?? cat}</Badge>
                <span className="text-slate-500 dark:text-slate-400">{count}</span>
              </div>
            ))}
          </div>
        </Card>
      )}

      <Card title="AI providers">
        {health ? (
          <div className="flex flex-wrap gap-3 text-sm">
            <span>
              Anthropic:{" "}
              {health.anthropic_configured ? (
                <Badge tone="green">configured</Badge>
              ) : (
                <Badge tone="amber">no API key</Badge>
              )}
            </span>
            <span>
              Ollama fallback: <Badge tone="slate">{health.ollama_url}</Badge>
            </span>
          </div>
        ) : (
          <p className="text-sm text-slate-400">Checking backend…</p>
        )}
      </Card>
    </div>
  );
}
