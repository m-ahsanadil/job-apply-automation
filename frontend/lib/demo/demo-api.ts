// In-browser stand-in for the FastAPI backend, used only when the app is built
// with NEXT_PUBLIC_DEMO_MODE=true (see lib/api.ts). Reads are served from the
// synthetic fixtures; every write is refused with one polite message, so the
// public demo never touches a network, a scraper, an AI provider or a browser.

import type { Job, LinkedInLead, LiveApi } from "../api";
import {
  DEMO_TOKEN,
  demoApplications,
  demoGigs,
  demoJobs,
  demoLeads,
  demoProfile,
  demoStats,
  demoUser,
  demoUsers,
} from "./fixtures";

export const DEMO_DISABLED_MESSAGE =
  "Disabled in the demo. Scraping, AI generation, applying and saving changes run only in the full local app.";

type MakeError = (status: number, message: string) => Error;

const copy = <T,>(value: T): T => structuredClone(value);

// Same ordering the backend uses for /jobs and /gigs: freshest posting first,
// then most recently scraped.
function byFreshness(a: Job, b: Job): number {
  if (a.date_posted !== b.date_posted) {
    if (a.date_posted == null) return 1;
    if (b.date_posted == null) return -1;
    return a.date_posted < b.date_posted ? 1 : -1;
  }
  return a.date_scraped < b.date_scraped ? 1 : a.date_scraped > b.date_scraped ? -1 : 0;
}

function matchesSearch(job: Job, search?: string): boolean {
  if (!search) return true;
  const needle = search.toLowerCase();
  return job.title.toLowerCase().includes(needle) || job.company.toLowerCase().includes(needle);
}

function filterJobs(
  source: Job[],
  params?: { status?: string; target_category?: string; search_location?: string; min_score?: number; search?: string }
): Job[] {
  return source
    .filter((j) => !params?.status || j.status === params.status)
    .filter((j) => !params?.target_category || j.target_category === params.target_category)
    .filter((j) => !params?.search_location || j.search_location === params.search_location)
    .filter((j) => params?.min_score == null || (j.match_score ?? -1) >= params.min_score)
    .filter((j) => matchesSearch(j, params?.search))
    .sort(byFreshness);
}

function page<T>(items: T[], limit = 20, offset = 0): T[] {
  return items.slice(Math.max(0, offset), Math.max(0, offset) + Math.max(0, limit));
}

function distinctLocations(source: Job[]): string[] {
  return [...new Set(source.map((j) => j.search_location).filter((l): l is string => !!l))].sort();
}

function csvCell(value: string): string {
  return /[",\r\n]/.test(value) ? `"${value.replace(/"/g, '""')}"` : value;
}

/** Client-side copy of the backend's /export/gigs.csv (same columns and order). */
function gigsCsv(gigs: Job[]): string {
  const header = ["Title", "Company", "Location", "Country searched", "Work mode", "Salary", "Posted", "Status", "Source site", "Job URL"];
  const rows = gigs.map((g) => [
    g.title, g.company, g.location, g.search_location ?? "", g.work_mode ?? "unknown",
    g.salary_text, g.date_posted ?? "", g.status, g.source_site, g.job_url,
  ]);
  return [header, ...rows].map((r) => r.map(csvCell).join(",")).join("\r\n") + "\r\n";
}

function download(content: string, type: string, filename: string): void {
  const url = URL.createObjectURL(new Blob([content], { type }));
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

export function createDemoApi(makeError: MakeError): LiveApi {
  const disabled = async (): Promise<never> => {
    throw makeError(403, DEMO_DISABLED_MESSAGE);
  };
  const notFound = (what: string): Error => makeError(404, `${what} not found`);
  const allJobs = (): Job[] => [...demoJobs, ...demoGigs];
  const findJob = (id: number): Job | undefined => allJobs().find((j) => j.id === id);

  return {
    health: async () => ({ status: "ok", ai: { anthropic_configured: true, ollama_url: "local only (not in demo)" } }),

    listProfiles: async () => [copy(demoProfile)],
    getActiveProfile: async () => copy(demoProfile),
    uploadResume: disabled,
    updateProfile: disabled,
    activateProfile: disabled,
    reanalyzeProfile: disabled,
    deleteProfile: disabled,
    updatePersonalInfo: disabled,
    syncGithubProjects: disabled,

    runScrape: disabled,

    listJobs: async (params) => copy(page(filterJobs(demoJobs, params), params?.limit, params?.offset)),
    listSearchLocations: async () => ({ locations: distinctLocations(demoJobs) }),
    countJobs: async (params) => ({ count: filterJobs(demoJobs, params).length }),
    deleteAllJobs: disabled,
    // The real export builds an .xlsx on the server; there is no spreadsheet
    // writer in the frontend, so the demo declines instead of faking a format.
    exportJobs: disabled,
    updateJobStatus: disabled,
    runMatch: disabled,

    getJob: async (id) => {
      const job = findJob(id);
      if (!job) throw notFound(`Job ${id}`);
      return copy(job);
    },

    generateApplication: disabled,
    getApplication: async (jobId) => {
      const app = demoApplications.find((a) => a.job_id === jobId);
      if (!app) throw notFound(`Application for job ${jobId}`);
      return copy(app);
    },
    updateApplication: disabled,

    // Read-only step of the apply flow: shows what would be filled in, using
    // the same field set as the backend's build_preview_fields. Confirming
    // (which opens a real browser) stays disabled.
    applyPreview: async (jobId) => {
      const job = findJob(jobId);
      if (!job) throw notFound(`Job ${jobId}`);
      if (job.status !== "shortlisted") throw makeError(422, "Only shortlisted jobs can be applied to.");
      const app = demoApplications.find((a) => a.job_id === jobId);
      if (!app) throw makeError(422, "Generate a cover letter for this job first (Job detail page).");
      const info = demoProfile.personal_info;
      const local = job.target_category === "karachi";
      const stats = demoStats();
      return {
        job_id: jobId,
        fields: {
          name: info.name,
          email: info.email,
          phone: info.phone,
          city: info.city,
          linkedin_url: info.linkedin_url,
          github_url: info.github_url,
          portfolio_url: info.portfolio_url,
          salary_expectation: local ? info.expected_salary_pkr : info.expected_salary_usd,
          salary_currency: local ? "PKR" : "USD",
          notice_period: info.notice_period,
          cover_letter: app.cover_letter,
          why_this_role: app.answers.why_this_role ?? "",
          why_this_company: app.answers.why_this_company ?? "",
        },
        resume_filename: demoProfile.resume_filename,
        can_proceed: true,
        blocked_reason: "",
        daily_count: stats.applied_today,
        daily_limit: stats.daily_apply_limit,
      };
    },
    applyConfirm: disabled,
    markApplied: disabled,
    applyStatus: async () => {
      const stats = demoStats();
      return { browser_busy: false, daily_count: stats.applied_today, daily_limit: stats.daily_apply_limit, min_gap_minutes: 5 };
    },

    getStats: async () => demoStats(),

    // No credentials exist in the demo: any sign-in enters as the fictional user.
    login: async () => ({ token: DEMO_TOKEN, user: copy(demoUser) }),
    me: async () => copy(demoUser),

    adminListUsers: async () => copy(demoUsers),
    adminCreateUser: disabled,
    adminResetPassword: disabled,
    adminDeleteUser: disabled,

    runLinkedInScrape: disabled,
    listLinkedInLeads: async (params) => {
      const leads: LinkedInLead[] = demoLeads.filter((l) => !params?.status || l.status === params.status);
      return copy(page(leads, params?.limit, params?.offset));
    },
    countLinkedInLeads: async (params) => ({
      count: demoLeads.filter((l) => !params?.status || l.status === params.status).length,
    }),
    draftLinkedInLead: disabled,
    updateLinkedInLeadStatus: disabled,
    downloadLeadEmail: disabled,

    runGigScrape: disabled,
    listGigs: async (params) => copy(page(filterJobs(demoGigs, params), params?.limit, params?.offset)),
    countGigs: async (params) => ({ count: filterJobs(demoGigs, params).length }),
    listGigLocations: async () => ({ locations: distinctLocations(demoGigs) }),
    deleteAllGigs: disabled,
    exportGigs: async (params) => {
      download(gigsCsv(filterJobs(demoGigs, params)), "text/csv", "quick_gigs.csv");
    },
  };
}
