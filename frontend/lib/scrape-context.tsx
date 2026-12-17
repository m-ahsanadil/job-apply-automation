"use client";

import { createContext, useCallback, useContext, useRef, useState } from "react";
import { api, ApiError, ScrapeResult } from "./api";

interface ScrapeState {
  running: boolean;
  notice: string;
  error: string;
  completedAt: number | null;
}

const IDLE: ScrapeState = { running: false, notice: "", error: "", completedAt: null };

interface ScrapeContextValue {
  jobs: ScrapeState;
  gigs: ScrapeState;
  runJobsScrape: () => Promise<void>;
  runGigsScrape: () => Promise<void>;
}

const ScrapeContext = createContext<ScrapeContextValue>({
  jobs: IDLE,
  gigs: IDLE,
  runJobsScrape: async () => {},
  runGigsScrape: async () => {},
});

export function useScrapeStatus() {
  return useContext(ScrapeContext);
}

function summarizeJobsScrape(r: ScrapeResult, byCategoryLabel: Record<string, string>): string {
  const byCategory = Object.entries(r.by_category)
    .map(([k, v]) => `${byCategoryLabel[k] ?? k}: ${v}`)
    .join(", ");
  return (
    `Scrape done — found ${r.total_found}, added ${r.new_jobs} new, ${r.duplicates} duplicates skipped. (${byCategory})` +
    ` Checked ${r.jobs_checked_for_expiry} old listing(s) for expiry, removed ${r.jobs_removed_expired}.` +
    (r.errors.length ? ` ${r.errors.length} site/keyword errors logged.` : "")
  );
}

function summarizeGigsScrape(r: ScrapeResult): string {
  return (
    `Scrape done — found ${r.total_found}, added ${r.new_jobs} new, ${r.duplicates} duplicates skipped. ` +
    `Filtered out ${r.jobs_removed_onsite} onsite/in-person and ${r.jobs_removed_senior_level} senior-level listing(s).` +
    (r.errors.length ? ` ${r.errors.length} site/keyword errors logged.` : "")
  );
}

const CATEGORY_LABEL: Record<string, string> = {
  remote_intl: "Remote (Intl)",
  karachi: "Karachi",
  saudi: "Saudi Arabia",
  other_intl: "Other Intl",
};

// Runs scrapes through a context that lives above page components (mounted
// once in AppShell) so an in-flight request — and its eventual result — is
// never lost just because the user navigated to a different section while
// it was running. The underlying fetch already keeps going server-side
// regardless of what's mounted; this just makes sure something is still
// listening for the answer.
export function ScrapeProvider({ children }: { children: React.ReactNode }) {
  const [jobs, setJobs] = useState<ScrapeState>(IDLE);
  const [gigs, setGigs] = useState<ScrapeState>(IDLE);
  const jobsRunning = useRef(false);
  const gigsRunning = useRef(false);

  const runJobsScrape = useCallback(async () => {
    if (jobsRunning.current) return;
    jobsRunning.current = true;
    setJobs((s) => ({ ...s, running: true, notice: "", error: "" }));
    try {
      const result = await api.runScrape();
      setJobs({ running: false, notice: summarizeJobsScrape(result, CATEGORY_LABEL), error: "", completedAt: Date.now() });
    } catch (e) {
      setJobs({ running: false, notice: "", error: (e as ApiError).message, completedAt: Date.now() });
    } finally {
      jobsRunning.current = false;
    }
  }, []);

  const runGigsScrape = useCallback(async () => {
    if (gigsRunning.current) return;
    gigsRunning.current = true;
    setGigs((s) => ({ ...s, running: true, notice: "", error: "" }));
    try {
      const result = await api.runGigScrape();
      setGigs({ running: false, notice: summarizeGigsScrape(result), error: "", completedAt: Date.now() });
    } catch (e) {
      setGigs({ running: false, notice: "", error: (e as ApiError).message, completedAt: Date.now() });
    } finally {
      gigsRunning.current = false;
    }
  }, []);

  return (
    <ScrapeContext.Provider value={{ jobs, gigs, runJobsScrape, runGigsScrape }}>{children}</ScrapeContext.Provider>
  );
}
