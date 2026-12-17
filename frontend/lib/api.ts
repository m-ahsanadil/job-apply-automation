import { createDemoApi } from "./demo/demo-api";

const API_BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export interface ExtractedProfile {
  detected_field: string;
  detected_roles: string[];
  search_keywords: string[];
  seniority: string;
  years_of_experience: number;
  top_skills: string[];
  certifications: string[];
  summary: string;
}

export interface PersonalInfo {
  name: string;
  email: string;
  phone: string;
  city: string;
  linkedin_url: string;
  github_url: string;
  portfolio_url: string;
  years_of_experience: number | null;
  expected_salary_pkr: string;
  expected_salary_usd: string;
  notice_period: string;
  willing_to_relocate: boolean;
  needs_visa_sponsorship: boolean;
  work_authorization: string;
  remote_preference: string;
}

export interface ProfileSettings {
  targets: Record<string, boolean>;
  target_locations: Record<string, string>;
  karachi_cities: string[];
  other_intl_countries: string[];
  gigs_countries: string[];
  match_threshold: number;
  daily_apply_limit: number;
  scrape_hour: number;
  scrape_minute: number;
  scheduler_enabled: boolean;
  auto_submit: boolean;
  results_per_search: number;
  max_keywords_per_scrape: number;
  max_matches_per_run: number;
}

export interface GithubProject {
  name: string;
  description: string;
  language: string;
  topics: string[];
  stars: number;
  url: string;
}

export interface Profile {
  id: number;
  name: string;
  is_active: boolean;
  status: string;
  resume_filename: string;
  ai_provider: string;
  profile: ExtractedProfile;
  personal_info: PersonalInfo;
  settings: ProfileSettings;
  resume_text_preview: string;
  github_projects: GithubProject[];
  github_synced_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface UploadResult {
  profile: Profile;
  warning: string;
}

export interface Job {
  id: number;
  profile_id: number;
  title: string;
  company: string;
  location: string;
  job_url: string;
  description: string;
  source_site: string;
  target_category: string;
  search_location: string | null;
  salary_text: string;
  date_posted: string | null;
  date_scraped: string;
  status: string;
  match_score: number | null;
  visa_sponsorship_likely: boolean | null;
  is_small_task_or_freelance: boolean | null;
  work_mode: string | null;
  match_reasons: string[];
  red_flags: string[];
  applied_at: string | null;
  filled_fields: string[];
  unrecognized_fields: string[];
  needs_manual_reason: string | null;
}

export interface MatchResult {
  profile_id: number;
  evaluated: number;
  shortlisted: number;
  rejected: number;
  remaining_new: number;
  errors: string[];
}

export interface ScrapeResult {
  profile_id: number;
  total_found: number;
  new_jobs: number;
  duplicates: number;
  by_category: Record<string, number>;
  errors: string[];
  match: MatchResult | null;
  jobs_checked_for_expiry: number;
  jobs_removed_expired: number;
  jobs_removed_onsite: number;
  jobs_removed_senior_level: number;
}

export interface Application {
  job_id: number;
  profile_id: number;
  cover_letter: string;
  answers: Record<string, string>;
  ai_provider: string;
  generated_at: string;
  updated_at: string;
}

export interface ApplyPreview {
  job_id: number;
  fields: Record<string, string>;
  resume_filename: string;
  can_proceed: boolean;
  blocked_reason: string;
  daily_count: number;
  daily_limit: number;
}

export interface ApplyConfirmResult {
  job_id: number;
  filled_fields: string[];
  unrecognized_fields: string[];
  needs_manual: boolean;
  warning: string;
}

export interface ApplyStatusInfo {
  browser_busy: boolean;
  daily_count: number;
  daily_limit: number;
  min_gap_minutes: number;
}

export interface DashboardStats {
  profile_id: number;
  scraped_today: number;
  shortlisted: number;
  applied_today: number;
  applied_this_week: number;
  daily_apply_limit: number;
  by_category: Record<string, number>;
  scheduler_enabled: boolean;
  scrape_hour: number;
  scrape_minute: number;
}

export interface LinkedInLead {
  id: number;
  profile_id: number;
  post_url: string;
  author_name: string;
  post_text: string;
  detected_email: string;
  matched_keywords: string[];
  status: string;
  email_subject: string;
  email_body: string;
  ai_provider: string;
  date_scraped: string;
  updated_at: string;
}

export interface LinkedInScrapeResult {
  profile_id: number;
  posts_found: number;
  new_leads: number;
  duplicates: number;
  with_email: number;
  removed_leads: number;
  errors: string[];
}

export interface AuthUser {
  id: number;
  phone: string;
  display_name: string;
  role: string;
  created_at: string;
}

export interface LoginResponse {
  token: string;
  user: AuthUser;
}

export interface CreateUserResult {
  user: AuthUser;
  password: string;
}

export interface DeletedCounts {
  profiles: number;
  jobs: number;
  applications: number;
  linkedin_leads: number;
}

const TOKEN_KEY = "job_apply_token";

export const tokenStore = {
  get: () => (typeof window === "undefined" ? null : localStorage.getItem(TOKEN_KEY)),
  set: (token: string) => localStorage.setItem(TOKEN_KEY, token),
  clear: () => localStorage.removeItem(TOKEN_KEY),
};

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const token = tokenStore.get();
  const headers = new Headers(init?.headers);
  if (token) headers.set("Authorization", `Bearer ${token}`);

  let res: Response;
  try {
    res = await fetch(`${API_BASE}${path}`, { ...init, headers });
  } catch {
    throw new ApiError(
      0,
      "Cannot reach the backend at " + API_BASE + ". Is uvicorn running on port 8000?"
    );
  }
  if (res.status === 401 && typeof window !== "undefined" && window.location.pathname !== "/login") {
    tokenStore.clear();
    window.location.href = "/login";
  }
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    } catch {
      /* keep statusText */
    }
    throw new ApiError(res.status, detail);
  }
  return res.json() as Promise<T>;
}

const liveApi = {
  health: () => request<{ status: string; ai: { anthropic_configured: boolean; ollama_url: string } }>("/health"),

  listProfiles: () => request<Profile[]>("/profiles"),
  getActiveProfile: () => request<Profile>("/profiles/active"),

  uploadResume: (file: File, name: string) => {
    const form = new FormData();
    form.append("file", file);
    form.append("name", name);
    return request<UploadResult>("/profiles/upload", { method: "POST", body: form });
  },

  updateProfile: (id: number, payload: { name?: string; profile?: ExtractedProfile; settings?: ProfileSettings }) =>
    request<Profile>(`/profiles/${id}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  activateProfile: (id: number) => request<Profile>(`/profiles/${id}/activate`, { method: "POST" }),
  reanalyzeProfile: (id: number) => request<UploadResult>(`/profiles/${id}/reanalyze`, { method: "POST" }),
  deleteProfile: (id: number) => request<{ ok: boolean }>(`/profiles/${id}`, { method: "DELETE" }),

  updatePersonalInfo: (id: number, info: PersonalInfo) =>
    request<PersonalInfo>(`/profiles/${id}/personal-info`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(info),
    }),

  syncGithubProjects: (id: number) => request<Profile>(`/profiles/${id}/sync-github`, { method: "POST" }),

  runScrape: () => request<ScrapeResult>("/scrape", { method: "POST" }),

  listJobs: (params?: {
    status?: string;
    target_category?: string;
    search_location?: string;
    min_score?: number;
    search?: string;
    limit?: number;
    offset?: number;
  }) => {
    const qs = new URLSearchParams();
    if (params?.status) qs.set("status", params.status);
    if (params?.target_category) qs.set("target_category", params.target_category);
    if (params?.search_location) qs.set("search_location", params.search_location);
    if (params?.min_score != null) qs.set("min_score", String(params.min_score));
    if (params?.search) qs.set("search", params.search);
    if (params?.limit != null) qs.set("limit", String(params.limit));
    if (params?.offset != null) qs.set("offset", String(params.offset));
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return request<Job[]>(`/jobs${suffix}`);
  },

  listSearchLocations: () => request<{ locations: string[] }>("/jobs-locations"),

  countJobs: (params?: { status?: string; target_category?: string; search_location?: string; search?: string }) => {
    const qs = new URLSearchParams();
    if (params?.status) qs.set("status", params.status);
    if (params?.target_category) qs.set("target_category", params.target_category);
    if (params?.search_location) qs.set("search_location", params.search_location);
    if (params?.search) qs.set("search", params.search);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return request<{ count: number }>(`/jobs-count${suffix}`);
  },

  deleteAllJobs: (includeApplied = false) =>
    request<{ deleted: number }>(`/jobs?include_applied=${includeApplied}`, { method: "DELETE" }),

  exportJobs: async (params?: { status?: string; target_category?: string }) => {
    // A plain <a href> download can't attach the Bearer token, so this route
    // (like everything else) needs an authenticated fetch — pull the bytes
    // as a blob and trigger the download ourselves.
    const qs = new URLSearchParams();
    if (params?.status) qs.set("status", params.status);
    if (params?.target_category) qs.set("target_category", params.target_category);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";

    const token = tokenStore.get();
    const headers = new Headers();
    if (token) headers.set("Authorization", `Bearer ${token}`);

    let res: Response;
    try {
      res = await fetch(`${API_BASE}/export/jobs.xlsx${suffix}`, { headers });
    } catch {
      throw new ApiError(0, "Cannot reach the backend at " + API_BASE + ". Is uvicorn running on port 8000?");
    }
    if (res.status === 401 && typeof window !== "undefined" && window.location.pathname !== "/login") {
      tokenStore.clear();
      window.location.href = "/login";
    }
    if (!res.ok) {
      let detail = res.statusText;
      try {
        const body = await res.json();
        detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
      } catch {
        /* keep statusText */
      }
      throw new ApiError(res.status, detail);
    }

    const blob = await res.blob();
    const disposition = res.headers.get("content-disposition") || "";
    const match = disposition.match(/filename="?([^"]+)"?/);
    const filename = match ? match[1] : "jobs.xlsx";

    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  },

  updateJobStatus: (id: number, status: string) =>
    request<Job>(`/jobs/${id}/status`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ status }),
    }),

  runMatch: () => request<MatchResult>("/match", { method: "POST" }),

  getJob: (id: number) => request<Job>(`/jobs/${id}`),

  generateApplication: (jobId: number) =>
    request<Application>(`/jobs/${jobId}/generate`, { method: "POST" }),

  getApplication: (jobId: number) => request<Application>(`/jobs/${jobId}/application`),

  updateApplication: (jobId: number, payload: { cover_letter?: string; answers?: Record<string, string> }) =>
    request<Application>(`/jobs/${jobId}/application`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  applyPreview: (jobId: number) => request<ApplyPreview>(`/apply/${jobId}/preview`),

  applyConfirm: (jobId: number, fields: Record<string, string>) =>
    request<ApplyConfirmResult>(`/apply/${jobId}/confirm`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ fields }),
    }),

  markApplied: (jobId: number) => request<Job>(`/jobs/${jobId}/mark-applied`, { method: "POST" }),

  applyStatus: () => request<ApplyStatusInfo>("/apply/status"),

  getStats: () => request<DashboardStats>("/stats"),

  login: (phone: string, password: string) =>
    request<LoginResponse>("/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ phone, password }),
    }),

  me: () => request<AuthUser>("/auth/me"),

  adminListUsers: () => request<AuthUser[]>("/admin/users"),

  adminCreateUser: (phone: string, display_name: string, role: string) =>
    request<CreateUserResult>("/admin/users", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ phone, display_name, role }),
    }),

  adminResetPassword: (userId: number) =>
    request<CreateUserResult>(`/admin/users/${userId}/reset-password`, { method: "POST" }),

  adminDeleteUser: (userId: number) =>
    request<{ ok: boolean; deleted: DeletedCounts }>(`/admin/users/${userId}`, { method: "DELETE" }),

  runLinkedInScrape: () => request<LinkedInScrapeResult>("/linkedin/scrape", { method: "POST" }),

  listLinkedInLeads: (params?: { status?: string; limit?: number; offset?: number }) => {
    const qs = new URLSearchParams();
    if (params?.status) qs.set("status", params.status);
    if (params?.limit != null) qs.set("limit", String(params.limit));
    if (params?.offset != null) qs.set("offset", String(params.offset));
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return request<LinkedInLead[]>(`/linkedin/leads${suffix}`);
  },

  countLinkedInLeads: (params?: { status?: string }) => {
    const qs = new URLSearchParams();
    if (params?.status) qs.set("status", params.status);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return request<{ count: number }>(`/linkedin/leads-count${suffix}`);
  },

  draftLinkedInLead: (leadId: number) =>
    request<LinkedInLead>(`/linkedin/leads/${leadId}/draft`, { method: "POST" }),

  updateLinkedInLeadStatus: (leadId: number, status: string) =>
    request<LinkedInLead>(`/linkedin/leads/${leadId}/status`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ status }),
    }),

  downloadLeadEmail: async (leadId: number) => {
    // Same authenticated-blob-download pattern as exportJobs — a plain <a
    // href> can't attach the Bearer token.
    const token = tokenStore.get();
    const headers = new Headers();
    if (token) headers.set("Authorization", `Bearer ${token}`);

    let res: Response;
    try {
      res = await fetch(`${API_BASE}/linkedin/leads/${leadId}/email.eml`, { headers });
    } catch {
      throw new ApiError(0, "Cannot reach the backend at " + API_BASE + ". Is uvicorn running on port 8000?");
    }
    if (res.status === 401 && typeof window !== "undefined" && window.location.pathname !== "/login") {
      tokenStore.clear();
      window.location.href = "/login";
    }
    if (!res.ok) {
      let detail = res.statusText;
      try {
        const body = await res.json();
        detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
      } catch {
        /* keep statusText */
      }
      throw new ApiError(res.status, detail);
    }

    const blob = await res.blob();
    const disposition = res.headers.get("content-disposition") || "";
    const match = disposition.match(/filename="?([^"]+)"?/);
    const filename = match ? match[1] : `lead_${leadId}.eml`;

    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  },

  runGigScrape: () => request<ScrapeResult>("/gigs/scrape", { method: "POST" }),

  listGigs: (params?: {
    status?: string;
    search_location?: string;
    search?: string;
    limit?: number;
    offset?: number;
  }) => {
    const qs = new URLSearchParams();
    if (params?.status) qs.set("status", params.status);
    if (params?.search_location) qs.set("search_location", params.search_location);
    if (params?.search) qs.set("search", params.search);
    if (params?.limit != null) qs.set("limit", String(params.limit));
    if (params?.offset != null) qs.set("offset", String(params.offset));
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return request<Job[]>(`/gigs${suffix}`);
  },

  countGigs: (params?: { status?: string; search_location?: string; search?: string }) => {
    const qs = new URLSearchParams();
    if (params?.status) qs.set("status", params.status);
    if (params?.search_location) qs.set("search_location", params.search_location);
    if (params?.search) qs.set("search", params.search);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return request<{ count: number }>(`/gigs-count${suffix}`);
  },

  listGigLocations: () => request<{ locations: string[] }>("/gigs-locations"),

  deleteAllGigs: (includeApplied = false) =>
    request<{ deleted: number }>(`/gigs?include_applied=${includeApplied}`, { method: "DELETE" }),

  exportGigs: async (params?: { status?: string; search_location?: string }) => {
    const qs = new URLSearchParams();
    if (params?.status) qs.set("status", params.status);
    if (params?.search_location) qs.set("search_location", params.search_location);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";

    const token = tokenStore.get();
    const headers = new Headers();
    if (token) headers.set("Authorization", `Bearer ${token}`);

    let res: Response;
    try {
      res = await fetch(`${API_BASE}/export/gigs.csv${suffix}`, { headers });
    } catch {
      throw new ApiError(0, "Cannot reach the backend at " + API_BASE + ". Is uvicorn running on port 8000?");
    }
    if (res.status === 401 && typeof window !== "undefined" && window.location.pathname !== "/login") {
      tokenStore.clear();
      window.location.href = "/login";
    }
    if (!res.ok) {
      let detail = res.statusText;
      try {
        const body = await res.json();
        detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
      } catch {
        /* keep statusText */
      }
      throw new ApiError(res.status, detail);
    }

    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "quick_gigs.csv";
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  },
};

export type LiveApi = typeof liveApi;

// Build-time switch for the public static demo. Next.js inlines NEXT_PUBLIC_*
// at build time, so a normal build keeps using the live backend unchanged.
export const DEMO_MODE = process.env.NEXT_PUBLIC_DEMO_MODE === "true";

export const api: LiveApi = DEMO_MODE
  ? createDemoApi((status, message) => new ApiError(status, message))
  : liveApi;
