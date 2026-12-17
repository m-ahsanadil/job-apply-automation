"use client";

import { Suspense, useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { api, ApiError, Job } from "@/lib/api";
import { useScrapeStatus } from "@/lib/scrape-context";
import { Alert, Badge, Button, Card } from "@/components/ui";

const PAGE_SIZE = 15;
const ROW_HEIGHT_PX = 41;

// Marketplaces JobSpy structurally can't scrape (login-walled / JS-heavy
// SPAs) — bookmarked here instead so Quick Gigs still points at them,
// grouped the same way the user's own reference guide grouped them.
const QUICK_LINKS: { group: string; links: { label: string; url: string }[] }[] = [
  {
    group: "Tech (any CS field)",
    links: [
      { label: "Upwork — Web/App dev, remote", url: "https://www.upwork.com/nx/search/jobs/?q=web%20development&sort=recency&location=Anywhere" },
      { label: "Freelancer.com — Programming", url: "https://www.freelancer.com/jobs/programming/" },
      { label: "Fiverr — Programming & Tech", url: "https://www.fiverr.com/categories/programming-tech" },
      { label: "LinkedIn — Entry-level remote, past week", url: "https://www.linkedin.com/jobs/search/?keywords=entry%20level%20developer&f_WT=2&f_TPR=r604800" },
      { label: "We Work Remotely — Programming", url: "https://weworkremotely.com/categories/remote-programming-jobs" },
      { label: "Remote OK — Junior/entry", url: "https://remoteok.com/remote-junior-jobs" },
    ],
  },
  {
    group: "Non-tech (any field — data entry, VA, social media)",
    links: [
      { label: "Upwork — Data entry, recent", url: "https://www.upwork.com/nx/search/jobs/?q=data%20entry&sort=recency&location=Anywhere" },
      { label: "Freelancer.com — Data processing", url: "https://www.freelancer.com/jobs/data-processing/" },
      { label: "Upwork — Social media marketing", url: "https://www.upwork.com/nx/search/jobs/?q=social%20media%20marketing&sort=recency" },
      { label: "Fiverr — Virtual assistant", url: "https://www.fiverr.com/categories/business/virtual-assistant" },
      { label: "PeoplePerHour — Job board", url: "https://www.peopleperhour.com/freelance-jobs" },
      { label: "Indeed — Remote, last 3 days", url: "https://www.indeed.com/jobs?q=remote&fromage=3" },
    ],
  },
  {
    group: "By country",
    links: [
      { label: "Rozee.pk — Remote (Pakistan)", url: "https://www.rozee.pk/remote-jobs" },
      { label: "Bayt.com — Remote (Saudi Arabia)", url: "https://www.bayt.com/en/saudi-arabia/jobs/remote-jobs/" },
      { label: "Reed.co.uk — Remote (UK)", url: "https://www.reed.co.uk/jobs/remote-jobs" },
      { label: "Indeed US — Remote, last 7 days", url: "https://www.indeed.com/jobs?q=remote+entry+level&fromage=7" },
      { label: "Upwork — Anywhere filter (global)", url: "https://www.upwork.com/nx/search/jobs/?location=Anywhere&sort=recency" },
    ],
  },
];

export default function GigsPage() {
  return (
    <Suspense fallback={<div className="mx-auto max-w-6xl text-sm text-slate-400">Loading…</div>}>
      <GigsPageInner />
    </Suspense>
  );
}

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

function GigsPageInner() {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();

  const [gigs, setGigs] = useState<Job[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(() => Number(searchParams.get("page") ?? 0));
  const [statusFilter, setStatusFilter] = useState(() => searchParams.get("status") ?? "");
  const [locationFilter, setLocationFilter] = useState(() => searchParams.get("location") ?? "");
  const [locationOptions, setLocationOptions] = useState<string[]>([]);
  const [searchInput, setSearchInput] = useState(() => searchParams.get("q") ?? "");
  const [search, setSearch] = useState(() => searchParams.get("q") ?? "");
  const [error, setError] = useState("");
  const [exporting, setExporting] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [notice, setNotice] = useState("");
  const { gigs: gigsScrape, runGigsScrape } = useScrapeStatus();

  useEffect(() => {
    const t = setTimeout(() => setSearch(searchInput.trim()), 300);
    return () => clearTimeout(t);
  }, [searchInput]);

  useEffect(() => {
    api
      .listGigLocations()
      .then((r) => setLocationOptions(r.locations))
      .catch(() => {});
  }, []);

  useEffect(() => {
    const params = new URLSearchParams();
    if (statusFilter) params.set("status", statusFilter);
    if (locationFilter) params.set("location", locationFilter);
    if (search) params.set("q", search);
    if (page) params.set("page", String(page));
    const qs = params.toString();
    router.replace(qs ? `${pathname}?${qs}` : pathname, { scroll: false });
  }, [statusFilter, locationFilter, search, page, pathname, router]);

  const refresh = useCallback(() => {
    const filters = {
      status: statusFilter || undefined,
      search_location: locationFilter || undefined,
      search: search || undefined,
    };
    api
      .listGigs({ ...filters, limit: PAGE_SIZE, offset: page * PAGE_SIZE })
      .then(setGigs)
      .catch((e: ApiError) => setError(e.message));
    api
      .countGigs(filters)
      .then((r) => setTotal(r.count))
      .catch(() => {});
  }, [statusFilter, locationFilter, search, page]);

  useEffect(() => {
    refresh();
  }, [refresh]);

  const [prevFilters, setPrevFilters] = useState({ statusFilter, locationFilter, search });
  useEffect(() => {
    const changed =
      prevFilters.statusFilter !== statusFilter ||
      prevFilters.locationFilter !== locationFilter ||
      prevFilters.search !== search;
    if (changed) {
      setPrevFilters({ statusFilter, locationFilter, search });
      setPage(0);
    }
  }, [statusFilter, locationFilter, search, prevFilters]);

  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));

  const flash = (msg: string) => {
    setNotice(msg);
    setTimeout(() => setNotice(""), 6000);
  };

  // The actual scrape runs through a shared context mounted above this page
  // (see components/app-shell.tsx), so it keeps going — and its result is
  // still delivered — even if you navigate away before it finishes.
  useEffect(() => {
    if (gigsScrape.completedAt == null) return;
    if (gigsScrape.notice) flash(gigsScrape.notice);
    if (gigsScrape.error) setError(gigsScrape.error);
    setPage(0);
    refresh();
    api.listGigLocations().then((r) => setLocationOptions(r.locations)).catch(() => {});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [gigsScrape.completedAt]);

  const setStatus = async (id: number, status: string) => {
    try {
      await api.updateJobStatus(id, status);
      refresh();
    } catch (e) {
      setError((e as ApiError).message);
    }
  };

  const deleteAllGigs = async () => {
    const confirmed = window.confirm(
      `Delete all ${total} Quick Gigs listing(s) shown for the active profile?\n\n` +
        `Gigs already marked "applied" are kept — everything else will be permanently removed.\n\n` +
        `This cannot be undone.`
    );
    if (!confirmed) return;

    setDeleting(true);
    setError("");
    try {
      const result = await api.deleteAllGigs(false);
      flash(`Deleted ${result.deleted} gig(s).`);
      setPage(0);
      refresh();
    } catch (e) {
      setError((e as ApiError).message);
    } finally {
      setDeleting(false);
    }
  };

  const exportToCsv = async () => {
    setExporting(true);
    setError("");
    try {
      await api.exportGigs({ status: statusFilter || undefined, search_location: locationFilter || undefined });
    } catch (e) {
      setError((e as ApiError).message);
    } finally {
      setExporting(false);
    }
  };

  function workModeBadge(mode: string | null) {
    if (mode === "remote") return <Badge tone="green">Remote</Badge>;
    if (mode === "onsite") return <Badge tone="red">Onsite</Badge>;
    return <Badge tone="slate">Not specified</Badge>;
  }

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Quick Gigs</h1>
          <p className="text-sm text-slate-500 dark:text-slate-400">
            Small remote/freelance tasks (data entry, VA, social media, Excel/Word, content writing) — any field,
            any degree level, entry-level only, last ~10 days. Onsite/in-person and senior-level postings are
            filtered out automatically; postings that don&apos;t mention either are kept and marked &quot;Not
            specified&quot;.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button variant="danger" onClick={deleteAllGigs} disabled={deleting || total === 0}>
            {deleting ? "Deleting…" : "Delete all gigs"}
          </Button>
          <Button variant="secondary" onClick={exportToCsv} disabled={exporting}>
            {exporting ? "Exporting…" : "Export to CSV"}
          </Button>
          <Button onClick={runGigsScrape} disabled={gigsScrape.running}>
            {gigsScrape.running ? "Scraping… (can take a minute)" : "Run scraper now"}
          </Button>
        </div>
      </header>

      {error && <Alert tone="error">{error}</Alert>}
      {notice && <Alert tone="ok">{notice}</Alert>}

      <Card title="Quick links" actions={<span className="text-xs font-normal normal-case text-slate-400">marketplaces that can't be scraped — always shows live results</span>}>
        <div className="grid gap-4 sm:grid-cols-3">
          {QUICK_LINKS.map((section) => (
            <div key={section.group}>
              <div className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400">
                {section.group}
              </div>
              <ul className="space-y-1.5">
                {section.links.map((link) => (
                  <li key={link.url}>
                    <a
                      href={link.url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="text-sm text-indigo-600 hover:underline dark:text-indigo-400"
                    >
                      {link.label}
                    </a>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
      </Card>

      <Card title="Scraped listings">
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
            <option value="shortlisted">New / not applied</option>
            <option value="applied">Applied</option>
            <option value="skipped">Skipped</option>
          </select>
          {locationOptions.length > 0 && (
            <select
              value={locationFilter}
              onChange={(e) => setLocationFilter(e.target.value)}
              className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm dark:border-slate-700 dark:bg-slate-950"
            >
              <option value="">All countries</option>
              {locationOptions.map((loc) => (
                <option key={loc} value={loc}>
                  {loc}
                </option>
              ))}
            </select>
          )}
        </div>

        <div className="overflow-x-auto" style={{ minHeight: PAGE_SIZE * ROW_HEIGHT_PX + 41 }}>
          <table className="w-full min-w-[52rem] text-left text-sm">
            <colgroup>
              <col className="w-[19%]" />
              <col className="w-[14%]" />
              <col className="w-[12%]" />
              <col className="w-[9%]" />
              <col className="w-[10%]" />
              <col className="w-[10%]" />
              <col className="w-[9%]" />
              <col className="w-[17%]" />
            </colgroup>
            <thead>
              <tr className="border-b border-slate-200 text-xs uppercase tracking-wide text-slate-500 dark:border-slate-800 dark:text-slate-400">
                <th className="py-2 pr-4">Title</th>
                <th className="py-2 pr-4">Company</th>
                <th className="py-2 pr-4">Location</th>
                <th className="py-2 pr-4">Posted</th>
                <th className="py-2 pr-4">Salary</th>
                <th className="py-2 pr-4">Work type</th>
                <th className="py-2 pr-4">Status</th>
                <th className="py-2 pr-4">Actions</th>
              </tr>
            </thead>
            <tbody>
              {gigs.map((g) => (
                <tr key={g.id} className="border-b border-slate-100 dark:border-slate-900">
                  <td className="max-w-xs truncate py-2 pr-4 font-medium">
                    <Link href={`/jobs/${g.id}`} className="hover:underline">
                      {g.title || "(untitled)"}
                    </Link>
                  </td>
                  <td className="py-2 pr-4 text-slate-600 dark:text-slate-300">{g.company}</td>
                  <td className="py-2 pr-4 text-slate-500 dark:text-slate-400">
                    {g.search_location ?? g.location}
                  </td>
                  <td className="py-2 pr-4 text-slate-500 dark:text-slate-400">{formatPostedAgo(g.date_posted)}</td>
                  <td className="py-2 pr-4">
                    {g.salary_text ? <Badge tone="green">{g.salary_text}</Badge> : <span className="text-slate-400">—</span>}
                  </td>
                  <td className="py-2 pr-4">{workModeBadge(g.work_mode)}</td>
                  <td className="py-2 pr-4">
                    <Badge
                      tone={
                        g.status === "applied" ? "green" : g.status === "skipped" ? "red" : "slate"
                      }
                    >
                      {g.status}
                    </Badge>
                  </td>
                  <td className="py-2 pr-4">
                    <div className="flex gap-2">
                      <Link href={`/jobs/${g.id}`} className="text-xs text-indigo-600 hover:underline dark:text-indigo-400">
                        View
                      </Link>
                      {g.status !== "applied" && g.status !== "skipped" && (
                        <button
                          onClick={() => setStatus(g.id, "skipped")}
                          className="text-xs text-slate-500 hover:underline dark:text-slate-400"
                        >
                          Skip
                        </button>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
              {gigs.length === 0 && (
                <tr>
                  <td colSpan={8} className="py-8 text-center text-sm text-slate-400">
                    {search ? "No gigs match your search." : 'No gigs yet — click "Run scraper now".'}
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
