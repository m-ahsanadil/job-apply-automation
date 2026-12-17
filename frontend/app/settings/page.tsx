"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { api, ApiError, Profile, ProfileSettings } from "@/lib/api";
import { Alert, Button, Card, ChipEditor, Field, inputClass } from "@/components/ui";

const CATEGORY_LABEL: Record<string, string> = {
  remote_intl: "Remote (International)",
  karachi: "Karachi",
  saudi: "Saudi Arabia",
  other_intl: "Other International",
};

export default function SettingsPage() {
  const [profile, setProfile] = useState<Profile | null>(null);
  const [draft, setDraft] = useState<ProfileSettings | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [saving, setSaving] = useState(false);

  const refresh = useCallback(() => {
    api
      .getActiveProfile()
      .then((p) => {
        setProfile(p);
        setDraft(p.settings);
      })
      .catch((e: ApiError) => {
        if (e.status !== 404) setError(e.message);
      });
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  const save = async () => {
    if (!profile || !draft) return;
    setSaving(true);
    setError("");
    try {
      const updated = await api.updateProfile(profile.id, { settings: draft });
      setProfile(updated);
      setDraft(updated.settings);
      setNotice("Settings saved.");
      setTimeout(() => setNotice(""), 4000);
    } catch (e) {
      setError((e as ApiError).message);
    } finally {
      setSaving(false);
    }
  };

  if (!profile || !draft) {
    return (
      <div className="mx-auto max-w-3xl space-y-4">
        <h1 className="text-2xl font-bold tracking-tight">Settings</h1>
        {error ? (
          <Alert tone="error">{error}</Alert>
        ) : (
          <p className="text-sm text-slate-400">
            No active profile yet —{" "}
            <Link href="/profiles" className="text-indigo-600 hover:underline dark:text-indigo-400">
              upload a resume
            </Link>{" "}
            first.
          </p>
        )}
      </div>
    );
  }

  const setTarget = (key: string, value: boolean) =>
    setDraft((d) => (d ? { ...d, targets: { ...d.targets, [key]: value } } : d));
  const setLocation = (key: string, value: string) =>
    setDraft((d) => (d ? { ...d, target_locations: { ...d.target_locations, [key]: value } } : d));

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <header>
        <h1 className="text-2xl font-bold tracking-tight">Settings</h1>
        <p className="text-sm text-slate-500 dark:text-slate-400">
          Applies to the active profile: <b>{profile.name}</b>. Search keywords and personal
          info are on the{" "}
          <Link href="/profiles" className="text-indigo-600 hover:underline dark:text-indigo-400">
            Profiles page
          </Link>
          .
        </p>
      </header>

      {error && <Alert tone="error">{error}</Alert>}
      {notice && <Alert tone="ok">{notice}</Alert>}

      <Card title="Search targets">
        <div className="space-y-3">
          {Object.entries(CATEGORY_LABEL).map(([key, label]) => (
            <div key={key} className="flex items-center justify-between gap-4 rounded-lg border border-slate-200 p-3 dark:border-slate-800">
              <div className="flex-1">
                <label className="flex items-center gap-2 text-sm font-medium">
                  <input
                    type="checkbox"
                    checked={draft.targets[key] ?? false}
                    onChange={(e) => setTarget(key, e.target.checked)}
                    className="h-4 w-4 accent-indigo-600"
                  />
                  {label}
                </label>

                {key === "karachi" && (
                  <div className="mt-2">
                    <ChipEditor
                      values={draft.karachi_cities}
                      onChange={(cities) => setDraft({ ...draft, karachi_cities: cities })}
                      placeholder="Add a city + Enter (e.g. Lahore, Pakistan)"
                    />
                    <p className="mt-1 text-xs text-slate-400">
                      Each city runs as a separate search — more cities means a longer scrape.
                    </p>
                  </div>
                )}

                {key === "other_intl" && (
                  <div className="mt-2">
                    <ChipEditor
                      values={draft.other_intl_countries}
                      onChange={(countries) => setDraft({ ...draft, other_intl_countries: countries })}
                      placeholder="Add a country + Enter (e.g. Ireland)"
                    />
                    <p className="mt-1 text-xs text-slate-400">
                      Each country runs as a separate search — more countries means a longer scrape.
                    </p>
                  </div>
                )}

                {key === "saudi" && (
                  <input
                    value={draft.target_locations[key] ?? ""}
                    onChange={(e) => setLocation(key, e.target.value)}
                    className={`${inputClass} mt-2`}
                    placeholder="Search location"
                    disabled={!draft.targets[key]}
                  />
                )}
              </div>
            </div>
          ))}
        </div>
        <p className="mt-3 text-xs text-slate-400">
          Jobs are sorted freshest-first (by posting date, then scrape time). Saudi Arabia and
          Other International are onsite-only-with-visa-sponsorship by design — jobs without a
          visa signal are auto-rejected regardless of match score.
        </p>
      </Card>

      <Card title="Quick Gigs">
        <ChipEditor
          values={draft.gigs_countries}
          onChange={(countries) => setDraft({ ...draft, gigs_countries: countries })}
          placeholder="Add a country + Enter (e.g. Canada)"
        />
        <p className="mt-2 text-xs text-slate-400">
          Countries searched on the{" "}
          <Link href="/gigs" className="text-indigo-600 hover:underline dark:text-indigo-400">
            Quick Gigs
          </Link>{" "}
          page (plus one global/remote-anywhere pass) — generic small remote/freelance tasks for
          any field or degree level, not matched against your resume. Each country runs as a
          separate search.
        </p>
      </Card>

      <Card title="Matching">
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Match threshold (0-100)" hint="Score at/above this is auto-shortlisted">
            <input
              type="number"
              min={0}
              max={100}
              value={draft.match_threshold}
              onChange={(e) => setDraft({ ...draft, match_threshold: Number(e.target.value) })}
              className={inputClass}
            />
          </Field>
          <Field label="Max matches per run" hint="Bounds one /match call's runtime">
            <input
              type="number"
              min={1}
              value={draft.max_matches_per_run}
              onChange={(e) => setDraft({ ...draft, max_matches_per_run: Number(e.target.value) })}
              className={inputClass}
            />
          </Field>
        </div>
      </Card>

      <Card title="Scraping">
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Keywords used per scrape" hint="Each keyword = one call per enabled category">
            <input
              type="number"
              min={1}
              value={draft.max_keywords_per_scrape}
              onChange={(e) => setDraft({ ...draft, max_keywords_per_scrape: Number(e.target.value) })}
              className={inputClass}
            />
          </Field>
          <Field label="Results per search">
            <input
              type="number"
              min={1}
              value={draft.results_per_search}
              onChange={(e) => setDraft({ ...draft, results_per_search: Number(e.target.value) })}
              className={inputClass}
            />
          </Field>
        </div>
      </Card>

      <Card title="Daily schedule">
        <div className="flex flex-wrap items-end gap-4">
          <label className="flex items-center gap-2 text-sm font-medium">
            <input
              type="checkbox"
              checked={draft.scheduler_enabled}
              onChange={(e) => setDraft({ ...draft, scheduler_enabled: e.target.checked })}
              className="h-4 w-4 accent-indigo-600"
            />
            Auto-scrape daily
          </label>
          <Field label="Hour (0-23)">
            <input
              type="number"
              min={0}
              max={23}
              value={draft.scrape_hour}
              onChange={(e) => setDraft({ ...draft, scrape_hour: Number(e.target.value) })}
              className={`${inputClass} w-24`}
            />
          </Field>
          <Field label="Minute (0-59)">
            <input
              type="number"
              min={0}
              max={59}
              value={draft.scrape_minute}
              onChange={(e) => setDraft({ ...draft, scrape_minute: Number(e.target.value) })}
              className={`${inputClass} w-24`}
            />
          </Field>
        </div>
      </Card>

      <Card title="Applying">
        <Field label="Daily application limit">
          <input
            type="number"
            min={1}
            value={draft.daily_apply_limit}
            onChange={(e) => setDraft({ ...draft, daily_apply_limit: Number(e.target.value) })}
            className={`${inputClass} w-32`}
          />
        </Field>
        <label className="mt-4 flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            checked={draft.auto_submit}
            onChange={(e) => setDraft({ ...draft, auto_submit: e.target.checked })}
            className="h-4 w-4 accent-indigo-600"
          />
          Auto-submit (advanced)
        </label>
        <p className="mt-1 text-xs text-amber-600 dark:text-amber-400">
          Currently has no effect — the applier never submits forms automatically, and the
          pre-fill review screen always shows regardless of this flag. Reserved for a future
          phase.
        </p>
      </Card>

      <Button onClick={save} disabled={saving}>
        {saving ? "Saving…" : "Save settings"}
      </Button>
    </div>
  );
}
