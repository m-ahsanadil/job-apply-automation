"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { api, ApiError, Job } from "@/lib/api";
import { Alert, Badge, Card } from "@/components/ui";

const CATEGORY_LABEL: Record<string, string> = {
  remote_intl: "Remote (Intl)",
  karachi: "Karachi",
  saudi: "Saudi Arabia",
  other_intl: "Other Intl",
};

const PAGE_SIZE = 15;

export default function AppliedPage() {
  const [jobs, setJobs] = useState<Job[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(0);
  const [error, setError] = useState("");
  const [expandedId, setExpandedId] = useState<number | null>(null);

  const refresh = useCallback(() => {
    api
      .listJobs({ status: "applied", limit: PAGE_SIZE, offset: page * PAGE_SIZE })
      .then(setJobs)
      .catch((e: ApiError) => setError(e.message));
    api
      .countJobs({ status: "applied" })
      .then((r) => setTotal(r.count))
      .catch(() => {});
  }, [page]);

  useEffect(() => {
    refresh();
  }, [refresh]);

  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <header>
        <h1 className="text-2xl font-bold tracking-tight">Applied</h1>
        <p className="text-sm text-slate-500 dark:text-slate-400">
          Every job you've marked as applied, with the exact data snapshot used at the time.
        </p>
      </header>

      {error && <Alert tone="error">{error}</Alert>}

      <Card>
        {jobs.length === 0 ? (
          <p className="py-8 text-center text-sm text-slate-400">
            No applications yet — shortlist and apply to jobs from the Jobs page.
          </p>
        ) : (
          <div className="divide-y divide-slate-100 dark:divide-slate-900">
            {jobs.map((j) => (
              <div key={j.id} className="py-3">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <Link href={`/jobs/${j.id}`} className="font-medium hover:underline">
                      {j.title || "(untitled)"}
                    </Link>
                    <div className="text-sm text-slate-500 dark:text-slate-400">
                      {j.company} · {j.location}
                    </div>
                    <div className="mt-1 flex flex-wrap gap-1.5">
                      <Badge tone="indigo">{CATEGORY_LABEL[j.target_category] ?? j.target_category}</Badge>
                      {j.match_score != null && <Badge tone="green">score {j.match_score}</Badge>}
                      <Badge tone="slate">
                        applied {j.applied_at ? new Date(j.applied_at).toLocaleString() : "—"}
                      </Badge>
                    </div>
                  </div>
                  <button
                    onClick={() => setExpandedId(expandedId === j.id ? null : j.id)}
                    className="text-xs text-indigo-600 hover:underline dark:text-indigo-400"
                  >
                    {expandedId === j.id ? "Hide snapshot" : "View data snapshot"}
                  </button>
                </div>

                {expandedId === j.id && <SnapshotViewer job={j} />}
              </div>
            ))}
          </div>
        )}

        {total > 0 && (
          <div className="mt-4 flex items-center justify-between text-sm text-slate-500 dark:text-slate-400">
            <span>
              {page * PAGE_SIZE + 1}–{Math.min(total, (page + 1) * PAGE_SIZE)} of {total}
            </span>
            <div className="flex items-center gap-3">
              <button
                onClick={() => setPage((p) => Math.max(0, p - 1))}
                disabled={page === 0}
                className="rounded-lg border border-slate-300 px-3 py-1.5 disabled:cursor-not-allowed disabled:opacity-40 dark:border-slate-700"
              >
                Prev
              </button>
              <span>
                Page {page + 1} of {totalPages}
              </span>
              <button
                onClick={() => setPage((p) => (p + 1 < totalPages ? p + 1 : p))}
                disabled={page + 1 >= totalPages}
                className="rounded-lg border border-slate-300 px-3 py-1.5 disabled:cursor-not-allowed disabled:opacity-40 dark:border-slate-700"
              >
                Next
              </button>
            </div>
          </div>
        )}
      </Card>
    </div>
  );
}

function SnapshotViewer({ job }: { job: Job }) {
  return (
    <div className="mt-3 rounded-lg bg-slate-50 p-4 text-sm dark:bg-slate-950">
      <div className="grid gap-4 sm:grid-cols-2">
        <div>
          <h4 className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400">
            Auto-filled fields ({job.filled_fields.length})
          </h4>
          {job.filled_fields.length > 0 ? (
            <div className="flex flex-wrap gap-1.5">
              {job.filled_fields.map((f) => (
                <Badge key={f} tone="green">
                  {f}
                </Badge>
              ))}
            </div>
          ) : (
            <span className="text-xs text-slate-400">
              No confirm step was recorded — marked applied without going through the review screen.
            </span>
          )}
        </div>
        {job.unrecognized_fields.length > 0 && (
          <div>
            <h4 className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400">
              Left empty ({job.unrecognized_fields.length})
            </h4>
            <div className="flex flex-wrap gap-1.5">
              {job.unrecognized_fields.map((f) => (
                <Badge key={f} tone="amber">
                  {f}
                </Badge>
              ))}
            </div>
          </div>
        )}
      </div>
      {job.needs_manual_reason && (
        <p className="mt-3 text-xs text-amber-600 dark:text-amber-400">
          Flagged during apply: {job.needs_manual_reason}
        </p>
      )}
      <div className="mt-3 flex justify-end">
        <a
          href={job.job_url}
          target="_blank"
          rel="noreferrer"
          className="text-xs text-indigo-600 hover:underline dark:text-indigo-400"
        >
          View original posting ↗
        </a>
      </div>
    </div>
  );
}
