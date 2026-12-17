"use client";

import { useCallback, useEffect, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import { api, Application, ApiError, ApplyConfirmResult, ApplyPreview, Job } from "@/lib/api";
import { Alert, Badge, Button, Card, Field, inputClass } from "@/components/ui";

const CATEGORY_LABEL: Record<string, string> = {
  remote_intl: "Remote (Intl)",
  karachi: "Karachi",
  saudi: "Saudi Arabia",
  other_intl: "Other Intl",
};

const ANSWER_LABELS: Record<string, string> = {
  why_this_role: "Why this role",
  why_this_company: "Why this company",
  salary_expectation: "Salary expectation",
  notice_period: "Notice period",
  visa_sponsorship: "Visa sponsorship",
  relocation: "Relocation",
};

const PREVIEW_FIELD_LABELS: Record<string, string> = {
  name: "Full name",
  email: "Email",
  phone: "Phone",
  city: "City",
  linkedin_url: "LinkedIn URL",
  github_url: "GitHub URL",
  portfolio_url: "Portfolio URL",
  salary_expectation: "Salary expectation",
  salary_currency: "Salary currency",
  notice_period: "Notice period",
  cover_letter: "Cover letter",
  why_this_role: "Why this role",
  why_this_company: "Why this company",
};

export default function JobDetailPage() {
  const params = useParams();
  const router = useRouter();
  const jobId = Number(params.id);

  const [job, setJob] = useState<Job | null>(null);
  const [application, setApplication] = useState<Application | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [generating, setGenerating] = useState(false);
  const [saving, setSaving] = useState(false);
  const [coverLetterDraft, setCoverLetterDraft] = useState("");
  const [answersDraft, setAnswersDraft] = useState<Record<string, string>>({});

  const [preview, setPreview] = useState<ApplyPreview | null>(null);
  const [previewFields, setPreviewFields] = useState<Record<string, string>>({});
  const [loadingPreview, setLoadingPreview] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [confirmResult, setConfirmResult] = useState<ApplyConfirmResult | null>(null);
  const [markingApplied, setMarkingApplied] = useState(false);

  const refresh = useCallback(() => {
    api.getJob(jobId).then(setJob).catch((e: ApiError) => setError(e.message));
    api
      .getApplication(jobId)
      .then((app) => {
        setApplication(app);
        setCoverLetterDraft(app.cover_letter);
        setAnswersDraft(app.answers);
      })
      .catch((e: ApiError) => {
        if (e.status !== 404) setError(e.message);
      });
  }, [jobId]);

  useEffect(() => {
    refresh();
  }, [refresh]);

  const flash = (msg: string) => {
    setNotice(msg);
    setTimeout(() => setNotice(""), 5000);
  };

  const generate = async () => {
    setGenerating(true);
    setError("");
    try {
      const app = await api.generateApplication(jobId);
      setApplication(app);
      setCoverLetterDraft(app.cover_letter);
      setAnswersDraft(app.answers);
      flash(`Cover letter + answers generated (${app.ai_provider}).`);
    } catch (e) {
      setError((e as ApiError).message);
    } finally {
      setGenerating(false);
    }
  };

  const save = async () => {
    setSaving(true);
    setError("");
    try {
      const app = await api.updateApplication(jobId, { cover_letter: coverLetterDraft, answers: answersDraft });
      setApplication(app);
      flash("Saved your edits.");
    } catch (e) {
      setError((e as ApiError).message);
    } finally {
      setSaving(false);
    }
  };

  const startApply = async () => {
    setLoadingPreview(true);
    setError("");
    setConfirmResult(null);
    try {
      const p = await api.applyPreview(jobId);
      setPreview(p);
      setPreviewFields(p.fields);
    } catch (e) {
      setError((e as ApiError).message);
    } finally {
      setLoadingPreview(false);
    }
  };

  const confirmAndOpenBrowser = async () => {
    setConfirming(true);
    setError("");
    try {
      const result = await api.applyConfirm(jobId, previewFields);
      setConfirmResult(result);
      flash("Browser opened — review the highlighted fields, then submit manually.");
      refresh();
    } catch (e) {
      setError((e as ApiError).message);
    } finally {
      setConfirming(false);
    }
  };

  const markApplied = async () => {
    setMarkingApplied(true);
    setError("");
    try {
      const updated = await api.markApplied(jobId);
      setJob(updated);
      setPreview(null);
      setConfirmResult(null);
      flash("Marked as applied.");
    } catch (e) {
      setError((e as ApiError).message);
    } finally {
      setMarkingApplied(false);
    }
  };

  if (!job) {
    return (
      <div className="mx-auto max-w-4xl">
        {error ? <Alert tone="error">{error}</Alert> : <p className="text-sm text-slate-400">Loading…</p>}
      </div>
    );
  }

  const wordCount = coverLetterDraft.trim() ? coverLetterDraft.trim().split(/\s+/).length : 0;

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      <button
        onClick={() => router.back()}
        className="text-sm text-indigo-600 hover:underline dark:text-indigo-400"
      >
        ← Back to Jobs
      </button>

      {error && <Alert tone="error">{error}</Alert>}
      {notice && <Alert tone="ok">{notice}</Alert>}

      <Card>
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <h1 className="text-xl font-bold">{job.title || "(untitled)"}</h1>
            <p className="text-sm text-slate-500 dark:text-slate-400">
              {job.company} · {job.location}
            </p>
            <div className="mt-2 flex flex-wrap gap-1.5">
              <Badge tone="indigo">{CATEGORY_LABEL[job.target_category] ?? job.target_category}</Badge>
              <Badge tone="slate">{job.source_site}</Badge>
              {job.match_score != null && (
                <Badge tone={job.match_score >= 70 ? "green" : "amber"}>score {job.match_score}</Badge>
              )}
              <Badge
                tone={
                  job.status === "applied"
                    ? "green"
                    : job.status === "rejected" || job.status === "skipped"
                    ? "red"
                    : job.status === "shortlisted"
                    ? "indigo"
                    : "slate"
                }
              >
                {job.status}
              </Badge>
              {job.visa_sponsorship_likely != null && (
                <Badge tone={job.visa_sponsorship_likely ? "green" : "slate"}>
                  visa {job.visa_sponsorship_likely ? "likely" : "unlikely"}
                </Badge>
              )}
              {job.is_small_task_or_freelance && <Badge tone="amber">freelance/small task</Badge>}
            </div>
          </div>
          <a
            href={job.job_url}
            target="_blank"
            rel="noreferrer"
            className="rounded-lg border border-slate-300 px-3.5 py-2 text-sm font-medium hover:bg-slate-100 dark:border-slate-700 dark:hover:bg-slate-800"
          >
            View original posting ↗
          </a>
        </div>

        {(job.match_reasons.length > 0 || job.red_flags.length > 0) && (
          <div className="mt-4 grid gap-4 sm:grid-cols-2">
            {job.match_reasons.length > 0 && (
              <div>
                <h3 className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400">
                  Match reasons
                </h3>
                <ul className="list-inside list-disc space-y-0.5 text-sm text-slate-600 dark:text-slate-300">
                  {job.match_reasons.map((r, i) => (
                    <li key={i}>{r}</li>
                  ))}
                </ul>
              </div>
            )}
            {job.red_flags.length > 0 && (
              <div>
                <h3 className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400">
                  Red flags
                </h3>
                <ul className="list-inside list-disc space-y-0.5 text-sm text-red-600 dark:text-red-400">
                  {job.red_flags.map((r, i) => (
                    <li key={i}>{r}</li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        )}

        <details className="mt-4">
          <summary className="cursor-pointer text-sm text-indigo-600 hover:underline dark:text-indigo-400">
            Show full job description
          </summary>
          <pre className="mt-2 max-h-80 overflow-auto whitespace-pre-wrap rounded-lg bg-slate-100 p-4 text-xs text-slate-600 dark:bg-slate-950 dark:text-slate-400">
            {job.description || "(no description scraped)"}
          </pre>
        </details>
      </Card>

      <Card
        title="Cover letter & application answers"
        actions={
          <Button onClick={generate} disabled={generating || job.status !== "shortlisted"}>
            {generating ? "Generating…" : application ? "Regenerate" : "Generate"}
          </Button>
        }
      >
        {job.status !== "shortlisted" && !application && (
          <Alert tone="warn">
            Only shortlisted jobs can have a cover letter generated. This job is currently &quot;{job.status}&quot;.
          </Alert>
        )}

        {application && (
          <div className="mt-4 space-y-4">
            <Field label={`Cover letter (${wordCount} words)`}>
              <textarea
                value={coverLetterDraft}
                onChange={(e) => setCoverLetterDraft(e.target.value)}
                rows={10}
                className={inputClass}
              />
            </Field>

            <div className="grid gap-4 sm:grid-cols-2">
              {Object.entries(answersDraft).map(([key, value]) => (
                <Field key={key} label={ANSWER_LABELS[key] ?? key}>
                  <textarea
                    value={value}
                    onChange={(e) => setAnswersDraft((a) => ({ ...a, [key]: e.target.value }))}
                    rows={2}
                    className={inputClass}
                  />
                </Field>
              ))}
            </div>

            <div className="flex items-center gap-3">
              <Button onClick={save} disabled={saving}>
                {saving ? "Saving…" : "Save edits"}
              </Button>
              <span className="text-xs text-slate-400">
                Generated with {application.ai_provider} · last updated{" "}
                {new Date(application.updated_at).toLocaleString()}
              </span>
            </div>
          </div>
        )}
      </Card>

      {job.status === "applied" ? (
        <Card title="Apply">
          <Alert tone="ok">
            Applied on {job.applied_at ? new Date(job.applied_at).toLocaleString() : "unknown date"}.
          </Alert>
        </Card>
      ) : (
        application && (
          <div id="apply">
          <Card
            title="Apply"
            actions={
              !preview && (
                <Button onClick={startApply} disabled={loadingPreview || job.status !== "shortlisted"}>
                  {loadingPreview ? "Loading…" : "Start application"}
                </Button>
              )
            }
          >
            {job.status === "needs_manual" && (
              <Alert tone="warn">
                This job needs manual handling: {job.needs_manual_reason || "too many fields could not be auto-filled."}
              </Alert>
            )}

            {preview && !confirmResult && (
              <div className="mt-4 space-y-4">
                <Alert tone="warn">
                  Review every field below before opening the browser. Nothing has been filled in yet — this is
                  editable. The bot will never click Submit for you.
                </Alert>
                {!preview.can_proceed && <Alert tone="error">{preview.blocked_reason}</Alert>}

                <div className="text-xs text-slate-500 dark:text-slate-400">
                  Applications today: {preview.daily_count} / {preview.daily_limit} · Resume to attach:{" "}
                  {preview.resume_filename}
                </div>

                <div className="grid gap-4 sm:grid-cols-2">
                  {Object.entries(previewFields).map(([key, value]) => (
                    <Field key={key} label={PREVIEW_FIELD_LABELS[key] ?? key}>
                      {key === "cover_letter" || key.startsWith("why_") ? (
                        <textarea
                          value={value}
                          onChange={(e) => setPreviewFields((f) => ({ ...f, [key]: e.target.value }))}
                          rows={3}
                          className={inputClass}
                        />
                      ) : (
                        <input
                          value={value}
                          onChange={(e) => setPreviewFields((f) => ({ ...f, [key]: e.target.value }))}
                          className={inputClass}
                        />
                      )}
                    </Field>
                  ))}
                </div>

                <div className="flex items-center gap-3">
                  <Button onClick={confirmAndOpenBrowser} disabled={confirming || !preview.can_proceed}>
                    {confirming ? "Opening browser…" : "Confirm & Open Browser"}
                  </Button>
                  <Button variant="secondary" onClick={() => setPreview(null)}>
                    Cancel
                  </Button>
                </div>
              </div>
            )}

            {confirmResult && (
              <div className="mt-4 space-y-3">
                {confirmResult.warning && <Alert tone="warn">{confirmResult.warning}</Alert>}
                {confirmResult.needs_manual && (
                  <Alert tone="error">
                    Too many fields could not be auto-filled — this job has been flagged &quot;needs manual&quot;.
                    Fill the remaining fields yourself in the browser window.
                  </Alert>
                )}
                <div>
                  <h3 className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400">
                    Auto-filled ({confirmResult.filled_fields.length})
                  </h3>
                  <div className="flex flex-wrap gap-1.5">
                    {confirmResult.filled_fields.map((f) => (
                      <Badge key={f} tone="green">
                        {f}
                      </Badge>
                    ))}
                  </div>
                </div>
                {confirmResult.unrecognized_fields.length > 0 && (
                  <div>
                    <h3 className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400">
                      Left empty — fill manually ({confirmResult.unrecognized_fields.length})
                    </h3>
                    <div className="flex flex-wrap gap-1.5">
                      {confirmResult.unrecognized_fields.map((f) => (
                        <Badge key={f} tone="amber">
                          {f}
                        </Badge>
                      ))}
                    </div>
                  </div>
                )}
                <Alert tone="ok">
                  Review the highlighted fields in the browser window, then submit the form manually there. Once
                  you've submitted it, click below.
                </Alert>
                <Button onClick={markApplied} disabled={markingApplied}>
                  {markingApplied ? "Saving…" : "Mark as Applied"}
                </Button>
              </div>
            )}
          </Card>
          </div>
        )
      )}
    </div>
  );
}
