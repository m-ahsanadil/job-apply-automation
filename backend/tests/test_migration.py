"""ensure_columns() must add the columns introduced by the LinkedIn/gigs/
liveness features to an existing database without losing rows."""
from sqlalchemy import inspect, text

from app.database import engine, ensure_columns
from app.models import Job, Profile

NEW_COLUMNS = {
    "profiles": ["github_projects_json", "github_synced_at"],
    "jobs": ["search_location", "liveness_checked_at", "work_mode"],
}


def test_ensure_columns_adds_feature_columns_and_keeps_rows(db, make_user, make_profile, make_job):
    profile = make_profile(make_user("fake-migration"), "Fake Legacy Profile")
    job = make_job(profile, "Fake legacy job")
    profile_id, job_id = profile.id, job.id
    db.close()

    # Turn the fresh tables back into the pre-feature schema.
    with engine.begin() as conn:
        for table, columns in NEW_COLUMNS.items():
            for column in columns:
                conn.execute(text(f"ALTER TABLE {table} DROP COLUMN {column}"))
    for table, columns in NEW_COLUMNS.items():
        assert not set(columns) & {c["name"] for c in inspect(engine).get_columns(table)}

    ensure_columns()

    for table, columns in NEW_COLUMNS.items():
        assert set(columns) <= {c["name"] for c in inspect(engine).get_columns(table)}
    db.expire_all()
    migrated_profile, migrated_job = db.get(Profile, profile_id), db.get(Job, job_id)
    assert migrated_profile.name == "Fake Legacy Profile"
    assert migrated_profile.github_projects == []
    assert migrated_job.title == "Fake legacy job"
    assert (migrated_job.search_location, migrated_job.liveness_checked_at, migrated_job.work_mode) == (None, None, None)


def test_linkedin_leads_table_exists():
    assert inspect(engine).has_table("linkedin_leads")
