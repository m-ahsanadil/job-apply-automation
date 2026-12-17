"use client";

import { Suspense, useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { api, ApiError, Job } from "@/lib/api";
import { useScrapeStatus } from "@/lib/scrape-context";
import { Alert, Badge, Button, Card } from "@/components/ui";

const CATEGORY_LABEL: Record<string, string> = {
  remote_intl: "Remote (Intl)",
  karachi: "Karachi",
  saudi: "Saudi Arabia",
  other_intl: "Other Intl",
};

const PAGE_SIZE = 15;
// Fixed row height so the table body doesn't shrink on a partial last page,
// which would make the pagination bar jump up and down between clicks.
const ROW_HEIGHT_PX = 41;

// JobSpy only gives day-granularity posting dates (no hour/minute), so this
// shows honest relative days rather than fake minute/hour precision.
function formatPostedAgo(datePosted: string | null): string {
  if (!datePosted) return "—";
  const posted = new Date(datePosted);
  if (Number.isNaN(posted.getTime())) return "—";
  const today = new Date();
  const postedUTC = Date.UTC(posted.getUTCFullYear(), posted.getUTCMonth(), posted.getUTCDate());
  const todayUTC = Date.UTC(today.getUTCFullYear(), today.getUTCMonth(), today.getUTCDate());
  const diffDays = Math.round((todayUTC - postedUTC) / 86400000);
  if (diffDays <= 0) return "Today";
  if (diffDays === 1) return "1 day ago";
  return `${diffDays} days ago`;
}

export default function JobsPage() {
  return (
    <Suspense fallback={<div className="mx-auto max-w-6xl text-sm text-slate-400">Loading…</div>}>
      <JobsPageInner />
    </Suspense>
  );
}

function JobsPageInner() {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();

  // Filters live in the URL (not just component state) so that navigating to
  // a job's detail page and hitting browser Back restores exactly what was
  // selected, instead of resetting to defaults on remount.
  const [jobs, setJobs] = useState<Job[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(() => Number(searchParams.get("page") ?? 0));
  const [statusFilter, setStatusFilter] = useState(() => searchParams.get("status") ?? "");
  const [categoryFilter, setCategoryFilter] = useState(() => searchParams.get("category") ?? "");
  const [locationFilter, setLocationFilter] = useState(() => searchParams.get("location") ?? "");
  const [locationOptions, setLocationOptions] = useState<string[]>([]);
  const [searchInput, setSearchInput] = useState(() => searchParams.get("q") ?? "");
  const [search, setSearch] = useState(() => searchParams.get("q") ?? "");
  const [error, setError] = useState("");
  const [exporting, setExporting] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [notice, setNotice] = useState("");
  const { jobs: jobsScrape, runJobsScrape } = useScrapeStatus();

  // Debounce the search box so we don't re-query on every keystroke.
  useEffect(() => {
    const t = setTimeout(() => setSearch(searchInput.trim()), 300);
    return () => clearTimeout(t);
  }, [searchInput]);

  useEffect(() => {
    api
      .listSearchLocations()
      .then((r) => setLocationOptions(r.locations))
      .catch(() => {});
  }, []);

  // Keep the URL in sync with the current filters/page (replace, not push,
  // so tweaking filters doesn't spam browser history with every keystroke).
  useEffect(() => {
    const params = new URLSearchParams();
    if (statusFilter) params.set("status", statusFilter);
    if (categoryFilter) params.set("category", categoryFilter);
    if (locationFilter) params.set("location", locationFilter);
    if (search) params.set("q", search);
    if (page) params.set("page", String(page));
    const qs = params.toString();
    router.replace(qs ? `${pathname}?${qs}` : pathname, { scroll: false });
  }, [statusFilter, categoryFilter, locationFilter, search, page, pathname, router]);

  const refresh = useCallback(() => {
    const filters = {
      status: statusFilter || undefined,
      target_category: categoryFilter || undefined,
      search_location: locationFilter || undefined,
      search: search || undefined,
    };
    api
      .listJobs({ ...filters, limit: PAGE_SIZE, offset: page * PAGE_SIZE })
      .then(setJobs)
      .catch((e: ApiError) => setError(e.message));
    api
      .countJobs(filters)
      .then((r) => setTotal(r.count))
      .catch(() => {});
  }, [statusFilter, categoryFilter, locationFilter, search, page]);

  useEffect(() => {
    refresh();
  }, [refresh]);

  // Reset to page 1 whenever a filter (not the page itself) changes.
  const [prevFilters, setPrevFilters] = useState({ statusFilter, categoryFilter, locationFilter, search });
  useEffect(() => {
    const changed =
      prevFilters.statusFilter !== statusFilter ||
      prevFilters.categoryFilter !== categoryFilter ||
      prevFilters.locationFilter !== locationFilter ||
      prevFilters.search !== search;
    if (changed) {
      setPrevFilters({ statusFilter, categoryFilter, locationFilter, search });
      setPage(0);
    }
  }, [statusFilter, categoryFilter, locationFilter, search, prevFilters]);

  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));

  const flash = (msg: string) => {
    setNotice(msg);
    setTimeout(() => setNotice(""), 5000);
  };

  // The actual scrape runs through a shared context mounted above this page
  // (see components/app-shell.tsx), so it keeps going — and its result is
  // still delivered — even if you navigate away before it finishes.
  useEffect(() => {
    if (jobsScrape.completedAt == null) return;
    if (jobsScrape.notice) flash(jobsScrape.notice);
    if (jobsScrape.error) setError(jobsScrape.error);
    setPage(0);
    refresh();
    api.listSearchLocations().then((r) => setLocationOptions(r.locations)).catch(() => {});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [jobsScrape.completedAt]);

  const setStatus = async (id: number, status: string) => {
    try {
      await api.updateJobStatus(id, status);
      refresh();
    } catch (e) {
      setError((e as ApiError).message);
    }
  };

  const exportToExcel = async () => {
    setExporting(true);
    setError("");
    try {
      await api.exportJobs({ status: statusFilter || undefined, target_category: categoryFilter || undefined });
    } catch (e) {
      setError((e as ApiError).message);
    } finally {
      setExporting(false);
    }
  };

  const deleteAllJobs = async () => {
    const confirmed = window.confirm(
      `Delete all ${total} scraped job(s) shown for the active profile?\n\n` +
        `Jobs already marked "applied" are kept (your application history) — everything else ` +
        `(new/shortlisted/rejected/skipped/needs manual) will be permanently removed.\n\n` +
        `This cannot be undone.`
    );
    if (!confirmed) return;

    setDeleting(true);
    setError("");
    try {
      const result = await api.deleteAllJobs(false);
      flash(`Deleted ${result.deleted} job(s).`);
      setPage(0);
      refresh();
    } catch (e) {
      setError((e as ApiError).message);
    } finally {
      setDeleting(false);
    }
  };

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Jobs</h1>
          <p className="text-sm text-slate-500 dark:text-slate-400">
            Scraped for the active profile, across remote/Karachi/Saudi/other-international targets.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button variant="danger" onClick={deleteAllJobs} disabled={deleting || total === 0}>
            {deleting ? "Deleting…" : "Delete all jobs"}
          </Button>
          <Button variant="secondary" onClick={exportToExcel} disabled={exporting}>
            {exporting ? "Exporting…" : "Export to Excel"}
          </Button>
          <Button onClick={runJobsScrape} disabled={jobsScrape.running}>
            {jobsScrape.running ? "Scraping… (can take a minute)" : "Run scraper now"}
          </Button>
        </div>
      </header>

      {error && <Alert tone="error">{error}</Alert>}
      {notice && <Alert tone="ok">{notice}</Alert>}

      <Card>
        <div className="mb-4 flex flex-wrap gap-3">
          <input
            value={searchInput}
            onChange={(e) => setSearchInput(e.target.value)}
            placeholder="Search title or company…"
            className="min-w-56 flex-1 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm dark:border-slate-700 dark:bg-slate-950"
          />
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm dark:border-slate-700 dark:bg-slate-950"
          >
            <option value="">All statuses</option>
            <option value="new">New</option>
            <option value="shortlisted">Shortlisted</option>
            <option value="rejected">Rejected</option>
            <option value="applied">Applied</option>
            <option value="skipped">Skipped</option>
            <option value="needs_manual">Needs manual</option>
          </select>
          <select
            value={categoryFilter}
            onChange={(e) => setCategoryFilter(e.target.value)}
            className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm dark:border-slate-700 dark:bg-slate-950"
          >
            <option value="">All categories</option>
            {Object.entries(CATEGORY_LABEL).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
          {locationOptions.length > 0 && (
            <select
              value={locationFilter}
              onChange={(e) => setLocationFilter(e.target.value)}
              className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm dark:border-slate-700 dark:bg-slate-950"
            >
              <option value="">All locations</option>
              {locationOptions.map((loc) => (
                <option key={loc} value={loc}>
                  {loc}
                </option>
              ))}
            </select>
          )}
        </div>

        <div className="overflow-x-auto" style={{ minHeight: PAGE_SIZE * ROW_HEIGHT_PX + 41 }}>
          <table className="w-full min-w-[60rem] text-left text-sm">
            <colgroup>
              <col className="w-[17%]" />
              <col className="w-[13%]" />
              <col className="w-[10%]" />
              <col className="w-[9%]" />
              <col className="w-[10%]" />
              <col className="w-[8%]" />
              <col className="w-[6%]" />
              <col className="w-[8%]" />
              <col className="w-[8%]" />
              <col className="w-[11%]" />
            </colgroup>
            <thead>
              <tr className="border-b border-slate-200 text-xs uppercase tracking-wide text-slate-500 dark:border-slate-800 dark:text-slate-400">
                <th className="py-2 pr-4">Title</th>
                <th className="py-2 pr-4">Company</th>
                <th className="py-2 pr-4">Location</th>
                <th className="py-2 pr-4">Posted</th>
                <th className="py-2 pr-4">Salary</th>
                <th className="py-2 pr-4">Category</th>
                <th className="py-2 pr-4">Score</th>
                <th className="py-2 pr-4">Visa</th>
                <th className="py-2 pr-4">Status</th>
                <th className="py-2 pr-4">Actions</th>
              </tr>
            </thead>
            <tbody>
              {jobs.map((j) => (
                <tr key={j.id} className="border-b border-slate-100 dark:border-slate-900">
                  <td className="max-w-xs truncate py-2 pr-4 font-medium">
                    <Link href={`/jobs/${j.id}`} className="hover:underline">
                      {j.title || "(untitled)"}
                    </Link>
                  </td>
                  <td className="py-2 pr-4 text-slate-600 dark:text-slate-300">{j.company}</td>
                  <td className="py-2 pr-4 text-slate-500 dark:text-slate-400">{j.location}</td>
                  <td className="py-2 pr-4 text-slate-500 dark:text-slate-400">{formatPostedAgo(j.date_posted)}</td>
                  <td className="py-2 pr-4">
                    {j.salary_text ? (
                      <Badge tone="green">{j.salary_text}</Badge>
                    ) : (
                      <span className="text-slate-400">—</span>
                    )}
                  </td>
                  <td className="py-2 pr-4">
                    <Badge tone="indigo">{CATEGORY_LABEL[j.target_category] ?? j.target_category}</Badge>
                  </td>
                  <td className="py-2 pr-4">
                    {j.match_score != null ? (
                      <Badge tone={j.match_score >= 70 ? "green" : "amber"}>{j.match_score}</Badge>
                    ) : (
                      <span className="text-slate-400">—</span>
                    )}
                  </td>
                  <td className="py-2 pr-4">
                    {j.visa_sponsorship_likely == null ? (
                      <span className="text-slate-400">—</span>
                    ) : (
                      <Badge tone={j.visa_sponsorship_likely ? "green" : "slate"}>
                        {j.visa_sponsorship_likely ? "yes" : "no"}
                      </Badge>
                    )}
                  </td>
                  <td className="py-2 pr-4">
                    <Badge
                      tone={
                        j.status === "applied"
                          ? "green"
                          : j.status === "rejected" || j.status === "skipped"
                          ? "red"
                          : j.status === "shortlisted"
                          ? "indigo"
                          : "slate"
                      }
                    >
                      {j.status}
                    </Badge>
                  </td>
                  <td className="py-2 pr-4">
                    <div className="flex gap-2">
                      <Link href={`/jobs/${j.id}`} className="text-xs text-indigo-600 hover:underline dark:text-indigo-400">
                        View
                      </Link>
                      {j.status === "shortlisted" && (
                        <Link href={`/jobs/${j.id}#apply`} className="text-xs text-indigo-600 hover:underline dark:text-indigo-400">
                          Apply
                        </Link>
                      )}
                      {j.status !== "applied" && j.status !== "skipped" && (
                        <button
                          onClick={() => setStatus(j.id, "skipped")}
                          className="text-xs text-slate-500 hover:underline dark:text-slate-400"
                        >
                          Skip
                        </button>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
              {jobs.length === 0 && (
                <tr>
                  <td colSpan={10} className="py-8 text-center text-sm text-slate-400">
                    {search
                      ? "No jobs match your search."
                      : 'No jobs yet — confirm your active profile, then click "Run scraper now".'}
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>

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
