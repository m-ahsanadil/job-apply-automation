"use client";

import { useCallback, useEffect, useState } from "react";
import { api, ApiError, LinkedInLead } from "@/lib/api";
import { Alert, Badge, Button, Card } from "@/components/ui";

const PAGE_SIZE = 15;

export default function LinkedInLeadsPage() {
  const [leads, setLeads] = useState<LinkedInLead[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(0);
  const [statusFilter, setStatusFilter] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [scraping, setScraping] = useState(false);
  const [expandedId, setExpandedId] = useState<number | null>(null);
  const [busyLeadId, setBusyLeadId] = useState<number | null>(null);

  const refresh = useCallback(() => {
    const filters = { status: statusFilter || undefined };
    api
      .listLinkedInLeads({ ...filters, limit: PAGE_SIZE, offset: page * PAGE_SIZE })
      .then(setLeads)
      .catch((e: ApiError) => setError(e.message));
    api
      .countLinkedInLeads(filters)
      .then((r) => setTotal(r.count))
      .catch(() => {});
  }, [statusFilter, page]);

  useEffect(() => {
    refresh();
  }, [refresh]);

  useEffect(() => {
    setPage(0);
  }, [statusFilter]);

  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));

  const flash = (msg: string) => {
    setNotice(msg);
    setTimeout(() => setNotice(""), 6000);
  };

  const runScrape = async () => {
    setScraping(true);
    setError("");
    try {
      const result = await api.runLinkedInScrape();
      flash(
        `Scrape done — ${result.posts_found} posts scanned, ${result.new_leads} new lead(s) ` +
          `(${result.with_email} with a detected email), ${result.duplicates} duplicates skipped, ` +
          `${result.removed_leads} removed (post deleted).` +
          (result.errors.length ? ` ${result.errors.length} error(s) logged.` : "")
      );
      setPage(0);
      refresh();
    } catch (e) {
      setError((e as ApiError).message);
    } finally {
      setScraping(false);
    }
  };

  const draftEmail = async (id: number) => {
    setBusyLeadId(id);
    setError("");
    try {
      await api.draftLinkedInLead(id);
      flash("Email drafted.");
      refresh();
    } catch (e) {
      setError((e as ApiError).message);
    } finally {
      setBusyLeadId(null);
    }
  };

  const downloadEmail = async (id: number) => {
    setBusyLeadId(id);
    setError("");
    try {
      await api.downloadLeadEmail(id);
    } catch (e) {
      setError((e as ApiError).message);
    } finally {
      setBusyLeadId(null);
    }
  };

  const setStatus = async (id: number, status: string) => {
    try {
      await api.updateLinkedInLeadStatus(id, status);
      refresh();
    } catch (e) {
      setError((e as ApiError).message);
    }
  };

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">LinkedIn Leads</h1>
          <p className="text-sm text-slate-500 dark:text-slate-400">
            Best-effort scrape of LinkedIn feed posts that look like informal hiring posts
            (not the structured Jobs section — that&apos;s covered on the Jobs page).
          </p>
        </div>
        <Button onClick={runScrape} disabled={scraping}>
          {scraping ? "Scraping… (can take a minute)" : "Scrape LinkedIn now"}
        </Button>
      </header>

      <Alert tone="warn">
        This opens its own dedicated browser window (separate from the one used to apply to jobs)
        — log in there with a secondary LinkedIn account if you have one, so your primary account
        is never touched by this automation. First run opens blank; the login persists after that.
        Coverage is partial and selectors may need updates as LinkedIn changes its layout — scrape
        conservatively rather than repeatedly. Nothing here ever sends an email automatically:
        draft, download the .eml, review it in your own mail client, and send it yourself.
      </Alert>

      {error && <Alert tone="error">{error}</Alert>}
      {notice && <Alert tone="ok">{notice}</Alert>}

      <Card>
        <div className="mb-4 flex flex-wrap gap-3">
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm dark:border-slate-700 dark:bg-slate-950"
          >
            <option value="">All statuses</option>
            <option value="new">New</option>
            <option value="drafted">Drafted</option>
            <option value="sent">Sent</option>
            <option value="skipped">Skipped</option>
          </select>
        </div>

        {leads.length === 0 ? (
          <p className="py-8 text-center text-sm text-slate-400">
            No leads yet — click &quot;Scrape LinkedIn now&quot; to search for hiring posts
            matching your active profile&apos;s keywords.
          </p>
        ) : (
          <div className="divide-y divide-slate-100 dark:divide-slate-900">
            {leads.map((lead) => {
              const expanded = expandedId === lead.id;
              const busy = busyLeadId === lead.id;
              return (
                <div key={lead.id} className="py-3">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="min-w-0 flex-1 basis-64">
                      <div className="font-medium">{lead.author_name || "(unknown author)"}</div>
                      <p className={`text-sm text-slate-600 dark:text-slate-300 ${expanded ? "" : "line-clamp-2"}`}>
                        {lead.post_text || "(no text extracted)"}
                      </p>
                      <div className="mt-2 flex flex-wrap gap-1.5">
                        <Badge
                          tone={
                            lead.status === "sent"
                              ? "green"
                              : lead.status === "skipped"
                              ? "red"
                              : lead.status === "drafted"
                              ? "indigo"
                              : "slate"
                          }
                        >
                          {lead.status}
                        </Badge>
                        {lead.detected_email ? (
                          <Badge tone="green">{lead.detected_email}</Badge>
                        ) : (
                          <Badge tone="amber">no email detected — reach out manually</Badge>
                        )}
                        {lead.matched_keywords.map((k) => (
                          <Badge key={k} tone="slate">
                            {k}
                          </Badge>
                        ))}
                      </div>
                    </div>
                    <div className="flex shrink-0 flex-col items-end gap-2">
                      <div className="flex gap-2">
                        {lead.post_url && (
                          <a
                            href={lead.post_url}
                            target="_blank"
                            rel="noreferrer"
                            className="text-xs text-indigo-600 hover:underline dark:text-indigo-400"
                          >
                            View post ↗
                          </a>
                        )}
                        <button
                          onClick={() => setExpandedId(expanded ? null : lead.id)}
                          className="text-xs text-slate-500 hover:underline dark:text-slate-400"
                        >
                          {expanded ? "Show less" : "Show more"}
                        </button>
                      </div>
                      <div className="flex gap-2">
                        <Button variant="secondary" onClick={() => draftEmail(lead.id)} disabled={busy}>
                          {lead.email_body ? "Re-draft" : "Draft email"}
                        </Button>
                        {lead.email_body && lead.detected_email && (
                          <Button variant="secondary" onClick={() => downloadEmail(lead.id)} disabled={busy}>
                            Download .eml
                          </Button>
                        )}
                      </div>
                      <div className="flex gap-3 text-xs">
                        {lead.status !== "sent" && (
                          <button
                            onClick={() => setStatus(lead.id, "sent")}
                            className="text-emerald-600 hover:underline dark:text-emerald-400"
                          >
                            Mark sent
                          </button>
                        )}
                        {lead.status !== "skipped" && (
                          <button
                            onClick={() => setStatus(lead.id, "skipped")}
                            className="text-slate-500 hover:underline dark:text-slate-400"
                          >
                            Skip
                          </button>
                        )}
                      </div>
                    </div>
                  </div>

                  {expanded && lead.email_body && (
                    <div className="mt-3 rounded-lg bg-slate-50 p-4 text-sm dark:bg-slate-950">
                      <div className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400">
                        Drafted email ({lead.ai_provider})
                      </div>
                      <div className="font-medium">{lead.email_subject}</div>
                      <p className="mt-1 whitespace-pre-wrap text-slate-600 dark:text-slate-300">
                        {lead.email_body}
                      </p>
                    </div>
                  )}
                </div>
              );
            })}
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
