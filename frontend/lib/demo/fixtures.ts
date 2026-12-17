// Synthetic sample data for the public static demo (NEXT_PUBLIC_DEMO_MODE=true).
// Every person, company, post and link below is fictional. Links point at
// example.com / *.example (reserved for documentation) and phone numbers use
// the fictional 555-01xx range, so nothing here resolves to a real party.

import type {
  Application,
  AuthUser,
  DashboardStats,
  Job,
  LinkedInLead,
  Profile,
} from "../api";

// Dates are relative to page load so "Posted 2 days ago" stays believable.
function daysAgo(days: number, hour = 9): Date {
  const d = new Date();
  d.setUTCDate(d.getUTCDate() - days);
  d.setUTCHours(hour, 0, 0, 0);
  return d;
}
const isoDate = (days: number) => daysAgo(days).toISOString().slice(0, 10);
const isoTime = (days: number, hour = 9) => daysAgo(days, hour).toISOString();

export const DEMO_TOKEN = "demo-session";

export const demoUser: AuthUser = {
  id: 1,
  phone: "+1 555 0100",
  display_name: "Sample Candidate",
  role: "admin",
  created_at: isoTime(40),
};

export const demoUsers: AuthUser[] = [
  demoUser,
  { id: 2, phone: "+1 555 0101", display_name: "Second Tester", role: "user", created_at: isoTime(21) },
  { id: 3, phone: "+1 555 0102", display_name: "Third Tester", role: "user", created_at: isoTime(6) },
];

export const demoProfile: Profile = {
  id: 1,
  name: "Full-stack developer",
  is_active: true,
  status: "confirmed",
  resume_filename: "sample-candidate-resume.pdf",
  ai_provider: "anthropic",
  profile: {
    detected_field: "Software Engineering",
    detected_roles: ["Full-stack Developer", "Frontend Developer", "Backend Developer (Python)"],
    search_keywords: [
      "full stack developer",
      "react developer",
      "next.js developer",
      "python backend developer",
      "fastapi developer",
    ],
    seniority: "mid",
    years_of_experience: 3,
    top_skills: ["TypeScript", "React", "Next.js", "Python", "FastAPI", "PostgreSQL", "Docker", "Tailwind CSS"],
    certifications: ["Sample Cloud Practitioner (fictional)"],
    summary:
      "Full-stack developer with three years of experience building React/Next.js frontends and Python " +
      "(FastAPI) services. Comfortable owning a feature end to end: data model, API, UI and tests. " +
      "Looking for remote product teams or relocation with visa sponsorship.",
  },
  personal_info: {
    name: "Sample Candidate",
    email: "sample.candidate@example.com",
    phone: "+1 555 0100",
    city: "Karachi",
    linkedin_url: "https://example.com/in/sample-candidate",
    github_url: "https://example.com/gh/sample-candidate",
    portfolio_url: "https://sample-candidate.example.com",
    years_of_experience: 3,
    expected_salary_pkr: "350,000 / month",
    expected_salary_usd: "4,000 / month",
    notice_period: "1 month",
    willing_to_relocate: true,
    needs_visa_sponsorship: true,
    work_authorization: "Pakistan citizen",
    remote_preference: "remote first",
  },
  settings: {
    targets: { remote_intl: true, karachi: true, saudi: true, other_intl: true },
    target_locations: { karachi: "Karachi, Pakistan", saudi: "Saudi Arabia", other_intl: "United Arab Emirates" },
    karachi_cities: ["Karachi, Pakistan", "Lahore, Pakistan", "Islamabad, Pakistan"],
    other_intl_countries: ["Germany", "United Kingdom", "United Arab Emirates", "Canada"],
    gigs_countries: ["Pakistan", "United Kingdom", "United States"],
    match_threshold: 70,
    daily_apply_limit: 20,
    scrape_hour: 9,
    scrape_minute: 0,
    scheduler_enabled: true,
    auto_submit: false,
    results_per_search: 20,
    max_keywords_per_scrape: 5,
    max_matches_per_run: 30,
  },
  resume_text_preview:
    "SAMPLE CANDIDATE\nFull-stack Developer · Karachi · sample.candidate@example.com\n\n" +
    "EXPERIENCE\nSoftware Engineer, Example Product Studio (fictional), 2023 – present\n" +
    "- Built a Next.js customer portal used by 12 internal teams\n" +
    "- Moved a reporting job from cron scripts to a FastAPI service with tests\n\n" +
    "Junior Developer, Sample Agency (fictional), 2022 – 2023\n" +
    "- Shipped React dashboards and REST integrations for small-business clients\n\n" +
    "SKILLS\nTypeScript, React, Next.js, Python, FastAPI, PostgreSQL, Docker, Tailwind CSS",
  github_projects: [
    {
      name: "invoice-tracker",
      description: "Next.js + FastAPI app for tracking freelance invoices, with CSV import.",
      language: "TypeScript",
      topics: ["nextjs", "fastapi", "postgres"],
      stars: 14,
      url: "https://example.com/gh/sample-candidate/invoice-tracker",
    },
    {
      name: "queue-lab",
      description: "Small experiment comparing retry strategies for background jobs.",
      language: "Python",
      topics: ["python", "background-jobs"],
      stars: 6,
      url: "https://example.com/gh/sample-candidate/queue-lab",
    },
    {
      name: "ui-kit-playground",
      description: "Accessible React component sandbox with keyboard and screen-reader tests.",
      language: "TypeScript",
      topics: ["react", "accessibility"],
      stars: 3,
      url: "https://example.com/gh/sample-candidate/ui-kit-playground",
    },
  ],
  github_synced_at: isoTime(2),
  created_at: isoTime(40),
  updated_at: isoTime(2),
};

type JobSeed = Pick<Job, "id" | "title" | "company" | "location" | "target_category" | "status"> &
  Partial<Job> & { postedDaysAgo: number };

function makeJob(seed: JobSeed): Job {
  const { postedDaysAgo, ...rest } = seed;
  return {
    profile_id: demoProfile.id,
    job_url: `https://jobs.example.com/listing/${1000 + seed.id}`,
    description: "",
    source_site: "indeed",
    search_location: null,
    salary_text: "",
    date_posted: isoDate(postedDaysAgo),
    date_scraped: isoTime(Math.max(0, postedDaysAgo - 1), 7),
    match_score: null,
    visa_sponsorship_likely: null,
    is_small_task_or_freelance: false,
    work_mode: null,
    match_reasons: [],
    red_flags: [],
    applied_at: null,
    filled_fields: [],
    unrecognized_fields: [],
    needs_manual_reason: null,
    ...rest,
  };
}

function describe(company: string, role: string, stack: string, extra: string): string {
  return (
    `${company} is hiring a ${role}.\n\n` +
    `What you will do\n- Build and ship product features end to end\n- Work with ${stack}\n` +
    `- Review code and pair with other engineers\n\n` +
    `What we look for\n- 2+ years of professional experience\n- ${extra}\n\n` +
    `This is a fictional listing created for the demo.`
  );
}

const APPLIED_FIELDS = ["name", "email", "phone", "city", "linkedin_url", "github_url", "cover_letter"];

export const demoJobs: Job[] = [
  makeJob({
    id: 1, title: "Full-stack Engineer (React / FastAPI)", company: "Brightquill Software", location: "Remote",
    target_category: "remote_intl", search_location: "Remote", status: "shortlisted", postedDaysAgo: 0,
    source_site: "linkedin", salary_text: "USD 3,500–4,500 / month", match_score: 92,
    visa_sponsorship_likely: null, work_mode: "remote",
    match_reasons: ["Exact stack match: React, TypeScript, FastAPI", "Remote across time zones incl. PKT", "Mid-level scope fits 3 years"],
    description: describe("Brightquill Software", "full-stack engineer", "React, TypeScript and FastAPI", "Comfort owning features from database to UI"),
  }),
  makeJob({
    id: 2, title: "Frontend Developer (Next.js)", company: "Tidepool Analytics", location: "Berlin, Germany",
    target_category: "other_intl", search_location: "Germany", status: "shortlisted", postedDaysAgo: 1,
    source_site: "linkedin", salary_text: "EUR 55k–65k / year", match_score: 88,
    visa_sponsorship_likely: true, work_mode: "hybrid",
    match_reasons: ["Next.js and Tailwind listed as core stack", "Explicitly offers relocation + visa support"],
    red_flags: ["German is listed as a plus"],
    description: describe("Tidepool Analytics", "frontend developer", "Next.js, Tailwind CSS and charts", "Experience with data-heavy dashboards"),
  }),
  makeJob({
    id: 3, title: "Python Backend Developer", company: "Copperleaf Payments", location: "Karachi, Pakistan",
    target_category: "karachi", search_location: "Karachi, Pakistan", status: "shortlisted", postedDaysAgo: 0,
    salary_text: "PKR 300,000–380,000 / month", match_score: 84, visa_sponsorship_likely: false, work_mode: "onsite",
    match_reasons: ["FastAPI + PostgreSQL match", "Same city, no relocation needed"],
    red_flags: ["Payments domain experience preferred"],
    description: describe("Copperleaf Payments", "Python backend developer", "FastAPI, PostgreSQL and queues", "Care for correctness in money flows"),
  }),
  makeJob({
    id: 4, title: "Software Engineer, Web Platform", company: "Lumenfold Health", location: "Riyadh, Saudi Arabia",
    target_category: "saudi", search_location: "Saudi Arabia", status: "shortlisted", postedDaysAgo: 2,
    source_site: "glassdoor", salary_text: "SAR 14,000–17,000 / month", match_score: 81,
    visa_sponsorship_likely: true, work_mode: "onsite",
    match_reasons: ["React + Node/Python web platform", "Employer sponsors work visa"],
    description: describe("Lumenfold Health", "web platform engineer", "React, Python and REST APIs", "Healthcare compliance awareness is a plus"),
  }),
  makeJob({
    id: 5, title: "React Developer (Contract, 6 months)", company: "Orchard Loop", location: "Remote",
    target_category: "remote_intl", search_location: "Remote", status: "shortlisted", postedDaysAgo: 3,
    salary_text: "USD 30–40 / hour", match_score: 78, is_small_task_or_freelance: true, work_mode: "remote",
    match_reasons: ["React + TypeScript", "Contract scope matches portfolio work"],
    red_flags: ["Contract only, renewal not guaranteed"],
    description: describe("Orchard Loop", "contract React developer", "React, TypeScript and Storybook", "Self-managed, async communication"),
  }),
  makeJob({
    id: 6, title: "Junior-Mid Full-stack Developer", company: "Kestrel Byte Studio", location: "Lahore, Pakistan",
    target_category: "karachi", search_location: "Lahore, Pakistan", status: "shortlisted", postedDaysAgo: 1,
    salary_text: "PKR 220,000–280,000 / month", match_score: 76, visa_sponsorship_likely: false, work_mode: "hybrid",
    match_reasons: ["Stack match: Next.js, Python", "Level matches exactly"],
    red_flags: ["Requires relocation to Lahore"],
    description: describe("Kestrel Byte Studio", "full-stack developer", "Next.js and Django/FastAPI", "Client-facing communication"),
  }),
  makeJob({
    id: 7, title: "Product Engineer", company: "Quietfield Systems", location: "Dubai, United Arab Emirates",
    target_category: "other_intl", search_location: "United Arab Emirates", status: "shortlisted", postedDaysAgo: 4,
    source_site: "linkedin", match_score: 73, visa_sponsorship_likely: true, work_mode: "onsite",
    match_reasons: ["Generalist product role, React + Python", "Visa and relocation package mentioned"],
    red_flags: ["Salary not listed"],
    description: describe("Quietfield Systems", "product engineer", "React, Python and AWS", "Product sense and user empathy"),
  }),
  makeJob({
    id: 8, title: "Frontend Engineer, Design Systems", company: "Juniper Arc Media", location: "Remote (EMEA)",
    target_category: "remote_intl", search_location: "Remote", status: "shortlisted", postedDaysAgo: 5,
    salary_text: "USD 4,000–5,000 / month", match_score: 71, work_mode: "remote",
    match_reasons: ["Accessibility + component library experience", "EMEA time zone overlap"],
    red_flags: ["Asks for 4+ years; candidate has 3"],
    description: describe("Juniper Arc Media", "design-systems frontend engineer", "React, Storybook and accessibility tooling", "A portfolio of reusable components"),
  }),
  makeJob({
    id: 9, title: "Full-stack Developer", company: "Ravenstone Cloud", location: "Remote",
    target_category: "remote_intl", search_location: "Remote", status: "applied", postedDaysAgo: 6,
    source_site: "linkedin", salary_text: "USD 3,800–4,600 / month", match_score: 90, work_mode: "remote",
    match_reasons: ["Exact stack: Next.js + FastAPI + Postgres", "Fully remote"],
    applied_at: isoTime(0, 8), filled_fields: APPLIED_FIELDS, unrecognized_fields: ["How did you hear about us?"],
    description: describe("Ravenstone Cloud", "full-stack developer", "Next.js, FastAPI and PostgreSQL", "Experience with background jobs"),
  }),
  makeJob({
    id: 10, title: "Software Engineer (Python)", company: "Halcyon Grid Energy", location: "Karachi, Pakistan",
    target_category: "karachi", search_location: "Karachi, Pakistan", status: "applied", postedDaysAgo: 7,
    salary_text: "PKR 320,000 / month", match_score: 82, visa_sponsorship_likely: false, work_mode: "onsite",
    match_reasons: ["Python services + data pipelines", "Local role"],
    applied_at: isoTime(2, 11), filled_fields: APPLIED_FIELDS, unrecognized_fields: [],
    description: describe("Halcyon Grid Energy", "Python software engineer", "Python, FastAPI and time-series data", "Interest in energy data"),
  }),
  makeJob({
    id: 11, title: "Web Developer", company: "Sandpiper EdTech", location: "Jeddah, Saudi Arabia",
    target_category: "saudi", search_location: "Saudi Arabia", status: "applied", postedDaysAgo: 8,
    source_site: "glassdoor", salary_text: "SAR 12,000 / month", match_score: 75,
    visa_sponsorship_likely: true, work_mode: "onsite",
    match_reasons: ["React + REST API work", "Sponsorship offered"],
    applied_at: isoTime(4, 10), filled_fields: APPLIED_FIELDS.slice(0, 5), unrecognized_fields: ["Iqama number", "Arabic level"],
    needs_manual_reason: "Two country-specific fields had to be filled by hand.",
    description: describe("Sandpiper EdTech", "web developer", "React and a Python API", "Interest in education products"),
  }),
  makeJob({
    id: 12, title: "Frontend Developer", company: "Bluefen Retail Tech", location: "Remote",
    target_category: "remote_intl", search_location: "Remote", status: "applied", postedDaysAgo: 12,
    match_score: 72, work_mode: "remote",
    match_reasons: ["React + TypeScript storefront work"],
    applied_at: isoTime(9, 14), filled_fields: [], unrecognized_fields: [],
    description: describe("Bluefen Retail Tech", "frontend developer", "React, TypeScript and headless commerce", "Performance tuning experience"),
  }),
  makeJob({
    id: 13, title: "Backend Engineer (Go / Python)", company: "Ironwood Freight Labs", location: "Toronto, Canada",
    target_category: "other_intl", search_location: "Canada", status: "needs_manual", postedDaysAgo: 3,
    source_site: "linkedin", salary_text: "CAD 85k–95k / year", match_score: 70,
    visa_sponsorship_likely: true, work_mode: "hybrid",
    match_reasons: ["Python backend experience", "Sponsorship mentioned"],
    red_flags: ["Go is the primary language"],
    filled_fields: ["name", "email"], unrecognized_fields: ["Custom assessment upload", "Work permit status", "Referral code"],
    needs_manual_reason: "Application form uses a multi-step custom widget the filler could not read.",
    description: describe("Ironwood Freight Labs", "backend engineer", "Go, Python and event streams", "Distributed systems curiosity"),
  }),
  makeJob({
    id: 14, title: "Senior Staff Engineer", company: "Pebblecrest Fintech", location: "London, United Kingdom",
    target_category: "other_intl", search_location: "United Kingdom", status: "rejected", postedDaysAgo: 2,
    source_site: "linkedin", salary_text: "GBP 120k+ / year", match_score: 34,
    visa_sponsorship_likely: true, work_mode: "onsite",
    match_reasons: ["Domain overlap with web platforms"],
    red_flags: ["Requires 10+ years and staff-level leadership", "Far above current seniority"],
    description: describe("Pebblecrest Fintech", "senior staff engineer", "JVM services and Kafka", "10+ years leading platform teams"),
  }),
  makeJob({
    id: 15, title: "iOS Developer (Swift)", company: "Fernway Travel Tech", location: "Remote",
    target_category: "remote_intl", search_location: "Remote", status: "rejected", postedDaysAgo: 1,
    match_score: 22, work_mode: "remote",
    red_flags: ["Native iOS / Swift only — not in the resume"],
    description: describe("Fernway Travel Tech", "iOS developer", "Swift and SwiftUI", "Published App Store apps"),
  }),
  makeJob({
    id: 16, title: "Data Entry Operator", company: "Saltmarsh Logistics Tech", location: "Islamabad, Pakistan",
    target_category: "karachi", search_location: "Islamabad, Pakistan", status: "rejected", postedDaysAgo: 0,
    salary_text: "PKR 60,000 / month", match_score: 12, work_mode: "onsite",
    red_flags: ["Not a software engineering role", "Well below experience level"],
    description: describe("Saltmarsh Logistics Tech", "data entry operator", "spreadsheets", "Typing speed of 40 wpm"),
  }),
  makeJob({
    id: 17, title: "QA Automation Engineer", company: "Wildgrain Foods Online", location: "Riyadh, Saudi Arabia",
    target_category: "saudi", search_location: "Saudi Arabia", status: "skipped", postedDaysAgo: 5,
    match_score: 58, visa_sponsorship_likely: true, work_mode: "onsite",
    match_reasons: ["Playwright experience is relevant"],
    red_flags: ["Primarily a QA role"],
    description: describe("Wildgrain Foods Online", "QA automation engineer", "Playwright and CI pipelines", "Test strategy experience"),
  }),
  makeJob({
    id: 18, title: "Next.js Developer", company: "Cobalt Meadow AI", location: "Remote",
    target_category: "remote_intl", search_location: "Remote", status: "new", postedDaysAgo: 0,
    source_site: "linkedin", work_mode: "remote",
    description: describe("Cobalt Meadow AI", "Next.js developer", "Next.js, server actions and an LLM API", "Interest in AI product UX"),
  }),
  makeJob({
    id: 19, title: "Software Developer", company: "Marlow & Finch Digital", location: "Karachi, Pakistan",
    target_category: "karachi", search_location: "Karachi, Pakistan", status: "new", postedDaysAgo: 0,
    salary_text: "PKR 250,000 / month",
    description: describe("Marlow & Finch Digital", "software developer", "React and Laravel", "Agency experience"),
  }),
  makeJob({
    id: 20, title: "Full-stack Engineer", company: "Slate & Sparrow Studio", location: "Hamburg, Germany",
    target_category: "other_intl", search_location: "Germany", status: "new", postedDaysAgo: 1,
    source_site: "glassdoor",
    description: describe("Slate & Sparrow Studio", "full-stack engineer", "TypeScript, Node.js and Python", "Open to relocating with visa support"),
  }),
];

export const demoGigs: Job[] = [
  makeJob({
    id: 101, title: "Convert PDF price list to Excel", company: "Sample Client A", location: "Remote",
    target_category: "gigs", search_location: "United Kingdom", status: "shortlisted", postedDaysAgo: 0,
    salary_text: "USD 40 fixed", is_small_task_or_freelance: true, work_mode: "remote",
    description: "Copy about 300 product rows from a PDF into a clean Excel sheet. Fictional listing for the demo.",
  }),
  makeJob({
    id: 102, title: "Fix responsive layout on a landing page", company: "Sample Client B", location: "Remote",
    target_category: "gigs", search_location: "United States", status: "shortlisted", postedDaysAgo: 1,
    salary_text: "USD 120 fixed", is_small_task_or_freelance: true, work_mode: "remote",
    description: "Header and pricing table break below 400 px wide. Fictional listing for the demo.",
  }),
  makeJob({
    id: 103, title: "Virtual assistant, 10 h/week", company: "Sample Client C", location: "Anywhere",
    target_category: "gigs", search_location: "Pakistan", status: "shortlisted", postedDaysAgo: 2,
    salary_text: "USD 8 / hour", is_small_task_or_freelance: true, work_mode: null,
    description: "Inbox triage and calendar scheduling. Fictional listing for the demo.",
  }),
  makeJob({
    id: 104, title: "Write 5 short blog posts on remote work", company: "Sample Client D", location: "Remote",
    target_category: "gigs", search_location: "United Kingdom", status: "applied", postedDaysAgo: 3,
    salary_text: "USD 75 fixed", is_small_task_or_freelance: true, work_mode: "remote", applied_at: isoTime(1, 16),
    description: "Five 600-word posts with a friendly tone. Fictional listing for the demo.",
  }),
  makeJob({
    id: 105, title: "Social media scheduling for a bakery", company: "Sample Client E", location: "Remote",
    target_category: "gigs", search_location: "Pakistan", status: "skipped", postedDaysAgo: 4,
    salary_text: "", is_small_task_or_freelance: true, work_mode: "remote",
    description: "Schedule two posts a day for a month. Fictional listing for the demo.",
  }),
  makeJob({
    id: 106, title: "Clean up a Google Sheets budget template", company: "Sample Client F", location: "Remote",
    target_category: "gigs", search_location: "United States", status: "shortlisted", postedDaysAgo: 5,
    salary_text: "USD 50 fixed", is_small_task_or_freelance: true, work_mode: "remote",
    description: "Fix broken formulas and add a summary tab. Fictional listing for the demo.",
  }),
];

function coverLetter(company: string, role: string, hook: string): string {
  return (
    `Dear ${company} hiring team,\n\n` +
    `I'm applying for the ${role} role. ${hook}\n\n` +
    `Over the last three years I've built React and Next.js frontends backed by Python (FastAPI) ` +
    `services, and I enjoy owning a feature from the data model through to the UI and its tests. ` +
    `At my current team I moved a fragile reporting job into a tested FastAPI service, which cut ` +
    `support tickets for that report to almost zero.\n\n` +
    `I'd welcome a short call to discuss how I could help ${company}.\n\n` +
    `Best regards,\nSample Candidate`
  );
}

function application(jobId: number, company: string, role: string, hook: string, whyCompany: string): Application {
  return {
    job_id: jobId,
    profile_id: demoProfile.id,
    cover_letter: coverLetter(company, role, hook),
    answers: {
      why_this_role: `The ${role} scope matches what I do best: shipping product features end to end.`,
      why_this_company: whyCompany,
      salary_expectation: "In line with the posted range",
      notice_period: demoProfile.personal_info.notice_period,
      visa_sponsorship: demoProfile.personal_info.needs_visa_sponsorship ? "Yes, required" : "Not required",
      relocation: "Open to relocation",
    },
    ai_provider: "anthropic",
    generated_at: isoTime(1, 10),
    updated_at: isoTime(1, 10),
  };
}

export const demoApplications: Application[] = [
  application(1, "Brightquill Software", "Full-stack Engineer", "Your stack (React, TypeScript, FastAPI) is exactly the one I use every day.", "Your public engineering blog on incremental migrations reflects how I like to work."),
  application(2, "Tidepool Analytics", "Frontend Developer (Next.js)", "Data-heavy dashboards in Next.js are the kind of UI I most enjoy building.", "I like that the product turns raw sensor data into decisions people can act on."),
  application(3, "Copperleaf Payments", "Python Backend Developer", "I care about correctness in flows where money moves, and I test them first.", "A local payments team solving real merchant problems is where I want to grow."),
  application(4, "Lumenfold Health", "Software Engineer, Web Platform", "Building a reliable web platform for clinicians is meaningful work to me.", "Healthcare software with a strong review culture matches my standards."),
  application(9, "Ravenstone Cloud", "Full-stack Developer", "I've shipped the same Next.js + FastAPI + Postgres stack in production.", "A remote-first team with written decision records suits how I work."),
];

const LEAD_EMAIL_BODY =
  "Hi,\n\nI saw your post about the open developer role. I'm a full-stack developer (React, Next.js, " +
  "Python/FastAPI) with three years of experience, and the scope you described matches projects I've " +
  "shipped. My portfolio: https://sample-candidate.example.com\n\nWould you be open to a short call this week?\n\n" +
  "Best regards,\nSample Candidate";

export const demoLeads: LinkedInLead[] = [
  {
    id: 1, profile_id: 1, post_url: "https://social.example.com/posts/1001", author_name: "Alex Example",
    post_text:
      "We're hiring! Looking for a full stack developer (React + Python) to join our small remote team. " +
      "Junior-mid welcome. Send your CV to jobs@brightquill.example and mention this post.",
    detected_email: "jobs@brightquill.example", matched_keywords: ["full stack developer", "react developer"],
    status: "drafted", email_subject: "Full-stack developer (React + Python) — Sample Candidate",
    email_body: LEAD_EMAIL_BODY, ai_provider: "anthropic", date_scraped: isoTime(0, 7), updated_at: isoTime(0, 8),
  },
  {
    id: 2, profile_id: 1, post_url: "https://social.example.com/posts/1002", author_name: "Jordan Placeholder",
    post_text:
      "Our team in Karachi needs a Next.js developer for a 3-month contract, possibly longer. DM me or email " +
      "talent@orchardloop.example with a short intro.",
    detected_email: "talent@orchardloop.example", matched_keywords: ["next.js developer"],
    status: "new", email_subject: "", email_body: "", ai_provider: "", date_scraped: isoTime(0, 7), updated_at: isoTime(0, 7),
  },
  {
    id: 3, profile_id: 1, post_url: "https://social.example.com/posts/1003", author_name: "Riley Sample",
    post_text:
      "Hiring a FastAPI developer to help us scale our API. Comment below if interested and I'll reach out.",
    detected_email: "", matched_keywords: ["fastapi developer", "python backend developer"],
    status: "new", email_subject: "", email_body: "", ai_provider: "", date_scraped: isoTime(1, 7), updated_at: isoTime(1, 7),
  },
  {
    id: 4, profile_id: 1, post_url: "https://social.example.com/posts/1004", author_name: "Sam Fictional",
    post_text:
      "Open role: React developer, remote, EMEA hours. Reach me at hiring@juniperarc.example — portfolio links appreciated.",
    detected_email: "hiring@juniperarc.example", matched_keywords: ["react developer"],
    status: "sent", email_subject: "React developer, remote — Sample Candidate",
    email_body: LEAD_EMAIL_BODY, ai_provider: "anthropic", date_scraped: isoTime(3, 7), updated_at: isoTime(2, 12),
  },
  {
    id: 5, profile_id: 1, post_url: "https://social.example.com/posts/1005", author_name: "Casey Demo",
    post_text: "Looking for a senior Java architect with 12+ years. On-site only.",
    detected_email: "", matched_keywords: ["full stack developer"],
    status: "skipped", email_subject: "", email_body: "", ai_provider: "", date_scraped: isoTime(4, 7), updated_at: isoTime(4, 9),
  },
];

/** Dashboard numbers derived from the fixtures so every page agrees. */
export function demoStats(): DashboardStats {
  const today = isoDate(0);
  const weekAgo = daysAgo(7).getTime();
  const scrapedToday = demoJobs.filter((j) => j.date_scraped.slice(0, 10) === today);
  const byCategory: Record<string, number> = { remote_intl: 0, karachi: 0, saudi: 0, other_intl: 0 };
  for (const j of scrapedToday) byCategory[j.target_category] = (byCategory[j.target_category] ?? 0) + 1;
  const applied = demoJobs.filter((j) => j.status === "applied" && j.applied_at);
  return {
    profile_id: demoProfile.id,
    scraped_today: scrapedToday.length,
    shortlisted: demoJobs.filter((j) => j.status === "shortlisted").length,
    applied_today: applied.filter((j) => j.applied_at!.slice(0, 10) === today).length,
    applied_this_week: applied.filter((j) => new Date(j.applied_at!).getTime() >= weekAgo).length,
    daily_apply_limit: demoProfile.settings.daily_apply_limit,
    by_category: byCategory,
    scheduler_enabled: demoProfile.settings.scheduler_enabled,
    scrape_hour: demoProfile.settings.scrape_hour,
    scrape_minute: demoProfile.settings.scrape_minute,
  };
}
