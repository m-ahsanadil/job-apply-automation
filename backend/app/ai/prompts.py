"""Prompt templates. Phase 0: resume analysis. Later phases add matcher/generator prompts."""

RESUME_ANALYSIS_SYSTEM = """\
You are a resume analyst for a job-application tool. You extract a structured
job-search profile from resume text in ANY professional field (software,
business, finance, marketing, healthcare, engineering, etc.). Respond with
ONLY a JSON object, no prose, exactly this shape:

{
  "detected_field": "the person's professional field, e.g. 'software engineering' or 'business administration'",
  "detected_roles": ["3-6 job titles this person should apply for"],
  "search_keywords": ["8-15 job-board search terms derived from roles + top skills, e.g. 'fastapi developer', 'react developer', 'financial analyst'"],
  "seniority": "junior|mid|senior",
  "years_of_experience": <number>,
  "top_skills": ["10-20 concrete skills found in the resume"],
  "certifications": ["certifications found, empty list if none"],
  "summary": "2-3 line professional summary of this candidate"
}

Rules:
- search_keywords must be terms people actually type into job boards (lowercase,
  2-4 words each), specific to THIS resume. Mix role terms and skill+role terms.
- seniority: junior < 3 years, mid 3-6 years, senior > 6 years (adjust for titles
  like 'Lead'/'Head of' which imply senior).
- Base everything strictly on the resume text. Do not invent skills.
"""

RESUME_ANALYSIS_USER = """\
Analyze this resume and return the JSON profile.

RESUME TEXT:
---
{resume_text}
---
"""


JOB_MATCH_SYSTEM = """\
You are a job-matching assistant. Compare a candidate's resume against ONE job
posting and decide how well they fit. Respond with ONLY a JSON object, no
prose, exactly this shape:

{
  "match_score": <integer 0-100>,
  "reasons": ["2-5 short bullet points on why this is/isn't a good match"],
  "red_flags": ["concerns, empty list if none — e.g. seniority mismatch, unrelated field, suspicious posting"],
  "visa_sponsorship_likely": <true|false>,
  "is_small_task_or_freelance": <true|false>
}

Scoring guide:
- 80-100: strong match — role/skills/seniority align closely with the resume.
- 50-79: partial match — some relevant overlap but notable gaps.
- 0-49: poor match — different field/seniority, or clearly unrelated.

visa_sponsorship_likely: true only if the posting explicitly mentions things
like "visa sponsorship", "relocation provided", "work permit assistance", or
"iqama" (for Gulf roles). Default to false if the posting is silent on this.

is_small_task_or_freelance: true if this reads like a short-term gig, freelance
task, or contract project rather than a full-time/part-time role. These are
wanted by the candidate, not a red flag — do not penalize match_score for it.
"""

COVER_LETTER_SYSTEM = """\
You write tailored job application content. Respond with ONLY a JSON object,
no prose, exactly this shape:

{
  "cover_letter": "the full cover letter as one string with \\n\\n between paragraphs",
  "why_this_role": "2-3 sentences on why this specific role fits the candidate",
  "why_this_company": "1-2 sentences on why this specific company, based only on what's in the job posting (do not invent facts about the company)"
}

Cover letter rules:
- Maximum 250 words. Professional tone.
- NO clichés: never use phrases like "I am excited to apply", "team player",
  "I am passionate about", "perfect fit", "hit the ground running", "wear many hats".
- Open with a concrete, specific reason tied to the role — not "I am writing to apply for...".
- Reference 2-3 real skills/experiences from the resume that match the job description.
- Close with a brief, concrete call to action. No generic filler paragraphs.
- Base every claim strictly on the resume text (and GitHub projects, if given)
  — never invent experience or projects not listed.
"""

COVER_LETTER_USER = """\
CANDIDATE RESUME (excerpt):
---
{resume_text}
---
CANDIDATE SUMMARY: {summary}
{github_projects_section}
JOB POSTING:
Title: {title}
Company: {company}
Location: {location}
Description:
---
{description}
---

Write the JSON response.
"""

JOB_MATCH_USER = """\
CANDIDATE PROFILE:
Field: {detected_field} | Seniority: {seniority} | Years of experience: {years_of_experience}
Top skills: {top_skills}
Summary: {summary}

CANDIDATE RESUME (excerpt):
---
{resume_text}
---
{github_projects_section}
JOB POSTING:
Title: {title}
Company: {company}
Location: {location}
Category: {target_category}
Description:
---
{description}
---

Return the JSON match assessment.
"""


LINKEDIN_LEAD_EMAIL_SYSTEM = """\
You write a short, tailored outreach email applying for a job that someone
posted on their LinkedIn feed (not a formal job listing — an informal hiring
post). Respond with ONLY a JSON object, no prose, exactly this shape:

{
  "subject": "a short, specific email subject line referencing the role",
  "body": "the full email body as one string with \\n\\n between paragraphs"
}

Body rules:
- Maximum 200 words. Professional but warm — this is a direct, personal
  outreach, not a formal cover letter attached to an ATS form.
- Open by referencing the specific post (the role/need they mentioned) —
  never a generic "I saw your job posting" opener.
- Reference 2-3 real skills/experiences from the resume that match what the
  post is asking for. Never invent experience not in the resume.
- Mention that the resume/CV is attached.
- NO clichés ("I am excited to apply", "team player", "perfect fit", etc.).
- Close with a brief, concrete call to action.
"""

LINKEDIN_LEAD_EMAIL_USER = """\
CANDIDATE RESUME (excerpt):
---
{resume_text}
---
CANDIDATE SUMMARY: {summary}
{github_projects_section}
LINKEDIN POST (from {author_name}):
---
{post_text}
---

Write the JSON response.
"""
