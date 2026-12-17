"""Deleting a profile and everything that belongs to it, in one place.

Used when a single profile is deleted and when an admin deletes a whole
user, so both paths remove exactly the same rows and folders.
"""
import shutil

from sqlalchemy.orm import Session

from .. import config
from ..models import Application, Job, LinkedInLead, Profile


def delete_profile_rows(db: Session, profile: Profile) -> dict[str, int]:
    """Stage deletion of the profile with its jobs, generated applications
    and LinkedIn leads.
    Does not commit: the caller commits, then calls `remove_profile_files`,
    so files are only removed once the database change has succeeded."""
    applications = (
        db.query(Application).filter(Application.profile_id == profile.id).delete(synchronize_session=False)
    )
    jobs = db.query(Job).filter(Job.profile_id == profile.id).delete(synchronize_session=False)
    linkedin_leads = (
        db.query(LinkedInLead).filter(LinkedInLead.profile_id == profile.id).delete(synchronize_session=False)
    )
    db.delete(profile)
    return {"jobs": jobs, "applications": applications, "linkedin_leads": linkedin_leads}


def remove_profile_files(profile_id: int) -> None:
    """Remove the profile's resume/personal-info folder and generated application files."""
    shutil.rmtree(config.APPLICATIONS_DIR / str(profile_id), ignore_errors=True)
    shutil.rmtree(config.PROFILES_DIR / str(profile_id), ignore_errors=True)
