import json
import logging
import shutil
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy.orm import Session

from .. import auth, config
from ..database import get_db
from ..logging_setup import log_event
from ..models import Profile, User
from ..schemas import (
    ExtractedProfile,
    GithubProject,
    PersonalInfo,
    ProfileOut,
    ProfileSettings,
    ProfileUpdate,
    UploadResult,
)
from ..services import github_enricher, profile_cleanup, resume_parser

router = APIRouter(prefix="/profiles", tags=["profiles"])
logger = logging.getLogger("profiles")


def _to_out(profile: Profile) -> ProfileOut:
    return ProfileOut(
        id=profile.id,
        name=profile.name,
        is_active=profile.is_active,
        status=profile.status,
        resume_filename=profile.resume_filename,
        ai_provider=profile.ai_provider,
        profile=ExtractedProfile(**profile.profile),
        personal_info=PersonalInfo(**profile.personal_info),
        settings=ProfileSettings(**profile.settings),
        resume_text_preview=profile.resume_text[:1200],
        github_projects=[GithubProject(**p) for p in profile.github_projects],
        github_synced_at=profile.github_synced_at,
        created_at=profile.created_at,
        updated_at=profile.updated_at,
    )


def _write_profile_files(profile: Profile) -> None:
    """Mirror DB state to config/profiles/{id}/ so files stay the source of truth on disk."""
    directory = config.profile_dir(profile.id)
    (directory / "resume_text.txt").write_text(profile.resume_text, encoding="utf-8")
    (directory / "profile.json").write_text(
        json.dumps(profile.profile, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    (directory / "personal_info.json").write_text(
        json.dumps(profile.personal_info, indent=2, ensure_ascii=False), encoding="utf-8"
    )


def get_profile_or_404(profile_id: int, db: Session, user: User) -> Profile:
    """Scoped to the requesting user — a profile belonging to someone else
    404s exactly like one that doesn't exist, so IDs can't be enumerated."""
    profile = db.get(Profile, profile_id)
    if not profile or profile.user_id != user.id:
        raise HTTPException(404, f"Profile {profile_id} not found")
    return profile


@router.post("/upload", response_model=UploadResult)
async def upload_resume(
    file: UploadFile = File(...),
    name: str = Form(""),
    db: Session = Depends(get_db),
    user: User = Depends(auth.get_current_user),
):
    """Upload a resume (PDF/DOCX): extract text, run AI analysis, create a DRAFT
    profile for the user to review and confirm."""
    suffix = Path(file.filename or "resume.pdf").suffix.lower()
    if suffix not in (".pdf", ".docx", ".doc"):
        raise HTTPException(400, "Only PDF and DOCX resumes are supported.")

    is_first_profile = db.query(Profile).filter(Profile.user_id == user.id).count() == 0

    profile = Profile(
        user_id=user.id,
        name=name.strip() or Path(file.filename or "Profile").stem,
        resume_filename=f"resume{suffix}",
    )
    profile.personal_info = PersonalInfo().model_dump()
    profile.settings = ProfileSettings().model_dump()
    profile.profile = ExtractedProfile().model_dump()
    db.add(profile)
    db.commit()  # commit early to get the profile id for its folder

    directory = config.profile_dir(profile.id)
    resume_path = directory / profile.resume_filename
    try:
        with resume_path.open("wb") as out:
            shutil.copyfileobj(file.file, out)
        resume_text = resume_parser.extract_text(resume_path)
    except resume_parser.ResumeParseError as exc:
        db.delete(profile)
        db.commit()
        shutil.rmtree(directory, ignore_errors=True)
        raise HTTPException(422, str(exc))
    except Exception as exc:
        db.delete(profile)
        db.commit()
        shutil.rmtree(directory, ignore_errors=True)
        logger.exception("resume upload failed")
        raise HTTPException(500, f"Failed to process resume: {exc}")

    extracted, provider, warning = resume_parser.analyze_resume(resume_text)

    profile.resume_text = resume_text
    profile.profile = extracted.model_dump()
    profile.ai_provider = provider
    # This user's first profile becomes active immediately; others activate on demand.
    if is_first_profile:
        profile.is_active = True
    db.commit()
    _write_profile_files(profile)

    log_event(
        "profile",
        f"Resume uploaded for profile '{profile.name}' (id={profile.id}, user={user.id})",
        f"provider={provider}, chars={len(resume_text)}",
    )
    return UploadResult(profile=_to_out(profile), warning=warning)


@router.get("", response_model=list[ProfileOut])
def list_profiles(db: Session = Depends(get_db), user: User = Depends(auth.get_current_user)):
    return [_to_out(p) for p in db.query(Profile).filter(Profile.user_id == user.id).order_by(Profile.id).all()]


@router.get("/active", response_model=ProfileOut)
def get_active_profile(db: Session = Depends(get_db), user: User = Depends(auth.get_current_user)):
    profile = db.query(Profile).filter(Profile.user_id == user.id, Profile.is_active.is_(True)).first()
    if not profile:
        raise HTTPException(404, "No active profile. Upload a resume first.")
    return _to_out(profile)


@router.get("/{profile_id}", response_model=ProfileOut)
def get_profile(profile_id: int, db: Session = Depends(get_db), user: User = Depends(auth.get_current_user)):
    return _to_out(get_profile_or_404(profile_id, db, user))


@router.put("/{profile_id}", response_model=ProfileOut)
def update_profile(
    profile_id: int,
    payload: ProfileUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(auth.get_current_user),
):
    """Save the user-reviewed profile. Marks a draft as confirmed."""
    profile = get_profile_or_404(profile_id, db, user)
    if payload.name is not None:
        profile.name = payload.name.strip() or profile.name
    if payload.profile is not None:
        profile.profile = payload.profile.model_dump()
        profile.status = "confirmed"
    if payload.settings is not None:
        profile.settings = payload.settings.model_dump()
    db.commit()
    _write_profile_files(profile)
    log_event("profile", f"Profile {profile.id} ('{profile.name}') updated")
    return _to_out(profile)


@router.post("/{profile_id}/activate", response_model=ProfileOut)
def activate_profile(profile_id: int, db: Session = Depends(get_db), user: User = Depends(auth.get_current_user)):
    profile = get_profile_or_404(profile_id, db, user)
    db.query(Profile).filter(Profile.user_id == user.id).update({Profile.is_active: False})
    profile.is_active = True
    db.commit()
    log_event("profile", f"Profile {profile.id} ('{profile.name}') set active for user {user.id}")
    return _to_out(profile)


@router.post("/{profile_id}/reanalyze", response_model=UploadResult)
def reanalyze_profile(profile_id: int, db: Session = Depends(get_db), user: User = Depends(auth.get_current_user)):
    """Re-run AI analysis on the stored resume text (e.g. after configuring a provider)."""
    profile = get_profile_or_404(profile_id, db, user)
    if not profile.resume_text:
        raise HTTPException(422, "Profile has no stored resume text.")
    extracted, provider, warning = resume_parser.analyze_resume(profile.resume_text)
    profile.profile = extracted.model_dump()
    profile.ai_provider = provider
    profile.status = "draft"  # re-extracted → needs review again
    db.commit()
    _write_profile_files(profile)
    log_event("profile", f"Profile {profile.id} re-analyzed", f"provider={provider}")
    return UploadResult(profile=_to_out(profile), warning=warning)


@router.delete("/{profile_id}")
def delete_profile(profile_id: int, db: Session = Depends(get_db), user: User = Depends(auth.get_current_user)):
    profile = get_profile_or_404(profile_id, db, user)
    was_active = profile.is_active
    name = profile.name
    profile_cleanup.delete_profile_rows(db, profile)
    db.commit()
    profile_cleanup.remove_profile_files(profile_id)
    if was_active:
        fallback = db.query(Profile).filter(Profile.user_id == user.id).order_by(Profile.id).first()
        if fallback:
            fallback.is_active = True
            db.commit()
    log_event("profile", f"Profile {profile_id} ('{name}') deleted")
    return {"ok": True}


@router.get("/{profile_id}/personal-info", response_model=PersonalInfo)
def get_personal_info(profile_id: int, db: Session = Depends(get_db), user: User = Depends(auth.get_current_user)):
    return PersonalInfo(**get_profile_or_404(profile_id, db, user).personal_info)


@router.put("/{profile_id}/personal-info", response_model=PersonalInfo)
def update_personal_info(
    profile_id: int,
    payload: PersonalInfo,
    db: Session = Depends(get_db),
    user: User = Depends(auth.get_current_user),
):
    profile = get_profile_or_404(profile_id, db, user)
    profile.personal_info = payload.model_dump()
    db.commit()
    _write_profile_files(profile)
    log_event("profile", f"Personal info updated for profile {profile.id}")
    return payload


@router.post("/{profile_id}/sync-github", response_model=ProfileOut)
def sync_github_projects(profile_id: int, db: Session = Depends(get_db), user: User = Depends(auth.get_current_user)):
    """Pulls public GitHub repos (via personal_info.github_url) as extra
    matching/cover-letter context. Public API, no OAuth required."""
    profile = get_profile_or_404(profile_id, db, user)
    github_url = profile.personal_info.get("github_url", "")
    try:
        projects = github_enricher.fetch_projects(github_url)
    except github_enricher.GithubEnrichError as exc:
        raise HTTPException(422, str(exc))

    profile.github_projects = projects
    profile.github_synced_at = datetime.now(timezone.utc)
    db.commit()

    log_event("profile", f"Synced {len(projects)} GitHub project(s) for profile {profile.id}")
    return _to_out(profile)
