"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError, ExtractedProfile, PersonalInfo, Profile } from "@/lib/api";
import { Alert, Badge, Button, Card, ChipEditor, Field, inputClass } from "@/components/ui";

export default function ProfilesPage() {
  const [profiles, setProfiles] = useState<Profile[]>([]);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [warning, setWarning] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const selected = profiles.find((p) => p.id === selectedId) ?? null;

  const refresh = useCallback(async (selectId?: number) => {
    try {
      const list = await api.listProfiles();
      setProfiles(list);
      setSelectedId((current) => {
        if (selectId != null) return selectId;
        if (current != null && list.some((p) => p.id === current)) return current;
        return list[0]?.id ?? null;
      });
      setError("");
    } catch (e) {
      setError((e as ApiError).message);
    }
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  const flash = (msg: string) => {
    setNotice(msg);
    setTimeout(() => setNotice(""), 4000);
  };

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <header>
        <h1 className="text-2xl font-bold tracking-tight">Profiles</h1>
        <p className="text-sm text-slate-500 dark:text-slate-400">
          Each uploaded resume becomes a profile. The AI suggests a job-search profile —
          you review, edit, and confirm it. The active profile drives all scraping and applying.
        </p>
      </header>

      {error && <Alert tone="error">{error}</Alert>}
      {warning && <Alert tone="warn">{warning}</Alert>}
      {notice && <Alert tone="ok">{notice}</Alert>}

      <UploadCard
        onUploaded={(result) => {
          setWarning(result.warning);
          refresh(result.profile.id);
          flash(
            `Resume analyzed with ${result.profile.ai_provider}. Review the extracted profile below, then save.`
          );
        }}
        onError={setError}
      />

      <div className="grid gap-6 lg:grid-cols-[280px_1fr]">
        <div className="space-y-3">
          {profiles.map((p) => (
            <button
              key={p.id}
              onClick={() => setSelectedId(p.id)}
              className={`w-full rounded-xl border p-4 text-left transition-colors ${
                p.id === selectedId
                  ? "border-indigo-500 bg-indigo-50 dark:bg-indigo-950/40"
                  : "border-slate-200 bg-white hover:border-slate-300 dark:border-slate-800 dark:bg-slate-900 dark:hover:border-slate-700"
              }`}
            >
              <div className="flex items-center justify-between gap-2">
                <span className="font-semibold">{p.name}</span>
                {p.is_active && <Badge tone="green">active</Badge>}
              </div>
              <div className="mt-1 text-xs text-slate-500 dark:text-slate-400">
                {p.profile.detected_field || "—"}
              </div>
              <div className="mt-2 flex gap-1.5">
                {p.status === "draft" ? (
                  <Badge tone="amber">draft — review</Badge>
                ) : (
                  <Badge tone="slate">confirmed</Badge>
                )}
                <Badge tone={p.ai_provider === "heuristic" ? "red" : "indigo"}>
                  {p.ai_provider || "?"}
                </Badge>
              </div>
            </button>
          ))}
          {profiles.length === 0 && (
            <p className="text-sm text-slate-400">No profiles yet — upload a resume above.</p>
          )}
        </div>

        {selected && (
          <div className="space-y-6">
            <ProfileEditor
              key={`profile-${selected.id}-${selected.updated_at}`}
              profile={selected}
              onSaved={(msg) => {
                refresh(selected.id);
                flash(msg);
              }}
              onWarning={setWarning}
              onError={setError}
            />
            <PersonalInfoEditor
              key={`pi-${selected.id}`}
              profile={selected}
              onSaved={() => {
                refresh(selected.id);
                flash("Personal info saved.");
              }}
              onError={setError}
            />
            <GithubProjectsCard
              key={`gh-${selected.id}`}
              profile={selected}
              onSynced={(count) => {
                refresh(selected.id);
                flash(`Synced ${count} GitHub project(s).`);
              }}
              onError={setError}
            />
          </div>
        )}
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ */
function UploadCard({
  onUploaded,
  onError,
}: {
  onUploaded: (r: { profile: Profile; warning: string }) => void;
  onError: (msg: string) => void;
}) {
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);

  const upload = async () => {
    const file = fileRef.current?.files?.[0];
    if (!file) {
      onError("Choose a PDF or DOCX resume first.");
      return;
    }
    setBusy(true);
    onError("");
    try {
      const result = await api.uploadResume(file, name);
      onUploaded(result);
      setName("");
      if (fileRef.current) fileRef.current.value = "";
    } catch (e) {
      onError((e as ApiError).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card title="Upload resume">
      <div className="flex flex-wrap items-end gap-3">
        <Field label="Resume file (PDF / DOCX)">
          <input
            ref={fileRef}
            type="file"
            accept=".pdf,.docx,.doc"
            className="block text-sm file:mr-3 file:rounded-lg file:border-0 file:bg-indigo-600 file:px-4 file:py-2 file:text-sm file:font-medium file:text-white hover:file:bg-indigo-500"
          />
        </Field>
        <Field label="Profile name (optional)">
          <input
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder='e.g. "Ahsan – Software"'
            className={inputClass}
          />
        </Field>
        <Button onClick={upload} disabled={busy}>
          {busy ? "Analyzing resume…" : "Upload & analyze"}
        </Button>
      </div>
      {busy && (
        <p className="mt-3 text-xs text-slate-500 dark:text-slate-400">
          Extracting text and running AI analysis — this can take up to a minute with Ollama.
        </p>
      )}
    </Card>
  );
}

/* ------------------------------------------------------------------ */
function ProfileEditor({
  profile,
  onSaved,
  onWarning,
  onError,
}: {
  profile: Profile;
  onSaved: (msg: string) => void;
  onWarning: (msg: string) => void;
  onError: (msg: string) => void;
}) {
  const [name, setName] = useState(profile.name);
  const [draft, setDraft] = useState<ExtractedProfile>(profile.profile);
  const [busy, setBusy] = useState(false);
  const [showResume, setShowResume] = useState(false);

  const set = <K extends keyof ExtractedProfile>(key: K, value: ExtractedProfile[K]) =>
    setDraft((d) => ({ ...d, [key]: value }));

  const run = async (fn: () => Promise<void>) => {
    setBusy(true);
    onError("");
    try {
      await fn();
    } catch (e) {
      onError((e as ApiError).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card
      title={`Extracted profile — ${profile.name}`}
      actions={
        <div className="flex flex-wrap gap-2">
          {!profile.is_active && (
            <Button
              variant="secondary"
              disabled={busy}
              onClick={() =>
                run(async () => {
                  await api.activateProfile(profile.id);
                  onSaved(`"${profile.name}" is now the active profile.`);
                })
              }
            >
              Set active
            </Button>
          )}
          <Button
            variant="secondary"
            disabled={busy}
            onClick={() =>
              run(async () => {
                const r = await api.reanalyzeProfile(profile.id);
                onWarning(r.warning);
                onSaved(`Re-analyzed with ${r.profile.ai_provider}. Review and save.`);
              })
            }
          >
            Re-analyze
          </Button>
          <Button
            variant="danger"
            disabled={busy}
            onClick={() => {
              if (!confirm(`Delete profile "${profile.name}" and its files?`)) return;
              run(async () => {
                await api.deleteProfile(profile.id);
                onSaved("Profile deleted.");
              });
            }}
          >
            Delete
          </Button>
        </div>
      }
    >
      {profile.status === "draft" && (
        <div className="mb-4">
          <Alert tone="warn">
            AI-suggested profile — review the fields below (especially search keywords),
            edit as needed, then <b>Save profile</b> to confirm.
          </Alert>
        </div>
      )}

      <div className="grid gap-4 md:grid-cols-2">
        <Field label="Profile name">
          <input value={name} onChange={(e) => setName(e.target.value)} className={inputClass} />
        </Field>
        <Field label="Detected field">
          <input
            value={draft.detected_field}
            onChange={(e) => set("detected_field", e.target.value)}
            className={inputClass}
          />
        </Field>
        <Field label="Seniority">
          <select
            value={draft.seniority}
            onChange={(e) => set("seniority", e.target.value)}
            className={inputClass}
          >
            <option value="junior">junior</option>
            <option value="mid">mid</option>
            <option value="senior">senior</option>
          </select>
        </Field>
        <Field label="Years of experience">
          <input
            type="number"
            min={0}
            step={0.5}
            value={draft.years_of_experience}
            onChange={(e) => set("years_of_experience", Number(e.target.value))}
            className={inputClass}
          />
        </Field>
      </div>

      <div className="mt-4 space-y-4">
        <Field
          label={`Search keywords (${draft.search_keywords.length}) — used verbatim as job-board queries`}
          hint="Aim for 8–15 terms people type into job boards."
        >
          <ChipEditor
            values={draft.search_keywords}
            onChange={(v) => set("search_keywords", v)}
          />
        </Field>
        <Field label={`Target roles (${draft.detected_roles.length})`}>
          <ChipEditor values={draft.detected_roles} onChange={(v) => set("detected_roles", v)} />
        </Field>
        <Field label={`Top skills (${draft.top_skills.length})`}>
          <ChipEditor values={draft.top_skills} onChange={(v) => set("top_skills", v)} />
        </Field>
        <Field label="Certifications">
          <ChipEditor values={draft.certifications} onChange={(v) => set("certifications", v)} />
        </Field>
        <Field label="Professional summary">
          <textarea
            value={draft.summary}
            onChange={(e) => set("summary", e.target.value)}
            rows={3}
            className={inputClass}
          />
        </Field>
      </div>

      <div className="mt-5 flex items-center gap-3">
        <Button
          disabled={busy}
          onClick={() =>
            run(async () => {
              await api.updateProfile(profile.id, { name, profile: draft });
              onSaved("Profile saved and confirmed.");
            })
          }
        >
          {busy ? "Saving…" : "Save profile"}
        </Button>
        <button
          onClick={() => setShowResume((s) => !s)}
          className="text-sm text-indigo-600 hover:underline dark:text-indigo-400"
        >
          {showResume ? "Hide" : "Show"} extracted resume text
        </button>
      </div>

      {showResume && (
        <pre className="mt-4 max-h-64 overflow-auto whitespace-pre-wrap rounded-lg bg-slate-100 p-4 text-xs text-slate-600 dark:bg-slate-950 dark:text-slate-400">
          {profile.resume_text_preview}
          {"\n…(preview of first 1200 characters)"}
        </pre>
      )}
    </Card>
  );
}

/* ------------------------------------------------------------------ */
function PersonalInfoEditor({
  profile,
  onSaved,
  onError,
}: {
  profile: Profile;
  onSaved: () => void;
  onError: (msg: string) => void;
}) {
  const [info, setInfo] = useState<PersonalInfo>(profile.personal_info);
  const [busy, setBusy] = useState(false);

  const set = <K extends keyof PersonalInfo>(key: K, value: PersonalInfo[K]) =>
    setInfo((i) => ({ ...i, [key]: value }));

  const text = (key: keyof PersonalInfo, label: string, hint?: string) => (
    <Field label={label} hint={hint}>
      <input
        value={(info[key] as string | number | null) ?? ""}
        onChange={(e) => set(key, e.target.value as never)}
        className={inputClass}
      />
    </Field>
  );

  return (
    <Card title="Personal info (used to fill application forms)">
      <div className="grid gap-4 md:grid-cols-2">
        {text("name", "Full name")}
        {text("email", "Email")}
        {text("phone", "Phone")}
        {text("city", "City")}
        {text("linkedin_url", "LinkedIn URL")}
        {text("github_url", "GitHub URL")}
        {text("portfolio_url", "Portfolio URL")}
        <Field label="Years of experience">
          <input
            type="number"
            min={0}
            step={0.5}
            value={info.years_of_experience ?? ""}
            onChange={(e) =>
              set("years_of_experience", e.target.value === "" ? null : Number(e.target.value))
            }
            className={inputClass}
          />
        </Field>
        {text("expected_salary_pkr", "Expected salary (PKR)", "used for Karachi jobs")}
        {text("expected_salary_usd", "Expected salary (USD)", "used for remote / international jobs")}
        {text("notice_period", "Notice period", 'e.g. "1 month" or "immediately"')}
        {text("work_authorization", "Work authorization")}
        <Field label="Remote preference">
          <select
            value={info.remote_preference}
            onChange={(e) => set("remote_preference", e.target.value)}
            className={inputClass}
          >
            <option value="">—</option>
            <option value="remote first">remote first</option>
            <option value="remote only">remote only</option>
            <option value="hybrid ok">hybrid ok</option>
            <option value="onsite ok">onsite ok</option>
          </select>
        </Field>
        <div className="flex items-end gap-6 pb-1">
          <label className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              checked={info.willing_to_relocate}
              onChange={(e) => set("willing_to_relocate", e.target.checked)}
              className="h-4 w-4 accent-indigo-600"
            />
            Willing to relocate
          </label>
          <label className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              checked={info.needs_visa_sponsorship}
              onChange={(e) => set("needs_visa_sponsorship", e.target.checked)}
              className="h-4 w-4 accent-indigo-600"
            />
            Needs visa sponsorship
          </label>
        </div>
      </div>
      <div className="mt-5">
        <Button
          disabled={busy}
          onClick={async () => {
            setBusy(true);
            onError("");
            try {
              await api.updatePersonalInfo(profile.id, info);
              onSaved();
            } catch (e) {
              onError((e as ApiError).message);
            } finally {
              setBusy(false);
            }
          }}
        >
          {busy ? "Saving…" : "Save personal info"}
        </Button>
      </div>
    </Card>
  );
}

/* ------------------------------------------------------------------ */
function GithubProjectsCard({
  profile,
  onSynced,
  onError,
}: {
  profile: Profile;
  onSynced: (count: number) => void;
  onError: (msg: string) => void;
}) {
  const [busy, setBusy] = useState(false);
  const hasGithubUrl = Boolean(profile.personal_info.github_url);

  const sync = async () => {
    setBusy(true);
    onError("");
    try {
      const updated = await api.syncGithubProjects(profile.id);
      onSynced(updated.github_projects.length);
    } catch (e) {
      onError((e as ApiError).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card
      title="GitHub projects (extra context for matching & cover letters)"
      actions={
        <Button variant="secondary" onClick={sync} disabled={busy || !hasGithubUrl}>
          {busy ? "Syncing…" : "Sync GitHub projects"}
        </Button>
      }
    >
      {!hasGithubUrl ? (
        <p className="text-sm text-slate-400">
          Add a GitHub URL in Personal Info above, then sync — no login required, this only reads
          your public repos.
        </p>
      ) : profile.github_projects.length === 0 ? (
        <p className="text-sm text-slate-400">
          Not synced yet. Public repos (non-fork, non-archived) will be used alongside your resume
          when scoring job matches and writing cover letters.
        </p>
      ) : (
        <div className="space-y-3">
          {profile.github_synced_at && (
            <p className="text-xs text-slate-400">
              Last synced {new Date(profile.github_synced_at).toLocaleString()}
            </p>
          )}
          <div className="grid gap-3 sm:grid-cols-2">
            {profile.github_projects.map((p) => (
              <a
                key={p.url}
                href={p.url}
                target="_blank"
                rel="noreferrer"
                className="rounded-lg border border-slate-200 p-3 text-sm hover:border-indigo-400 dark:border-slate-800 dark:hover:border-indigo-600"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-medium">{p.name}</span>
                  {p.language && <Badge tone="slate">{p.language}</Badge>}
                </div>
                {p.description && (
                  <p className="mt-1 line-clamp-2 text-xs text-slate-500 dark:text-slate-400">{p.description}</p>
                )}
              </a>
            ))}
          </div>
        </div>
      )}
    </Card>
  );
}
