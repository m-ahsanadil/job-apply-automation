from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from .. import auth
from ..database import get_db
from ..logging_setup import log_event
from ..models import Profile, User
from ..schemas import CreateUserRequest, CreateUserResult, UserOut
from ..services import profile_cleanup
from .auth import _user_out

router = APIRouter(prefix="/admin", tags=["admin"])


@router.get("/users", response_model=list[UserOut])
def list_users(db: Session = Depends(get_db), admin: User = Depends(auth.get_current_admin)):
    return [_user_out(u) for u in db.query(User).order_by(User.id).all()]


@router.post("/users", response_model=CreateUserResult)
def create_user(payload: CreateUserRequest, db: Session = Depends(get_db), admin: User = Depends(auth.get_current_admin)):
    phone = payload.phone.strip()
    if not phone:
        raise HTTPException(422, "Phone number is required.")
    if db.query(User).filter(User.phone == phone).first():
        raise HTTPException(409, f"A user with phone '{phone}' already exists.")
    if payload.role not in ("admin", "user"):
        raise HTTPException(422, "role must be 'admin' or 'user'.")

    password = auth.generate_password()
    user = User(
        phone=phone,
        password_hash=auth.hash_password(password),
        display_name=payload.display_name.strip(),
        role=payload.role,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    log_event("auth", f"Admin {admin.id} created user {user.id} ('{phone}', role={payload.role})")
    return CreateUserResult(user=_user_out(user), password=password)


@router.post("/users/{user_id}/reset-password", response_model=CreateUserResult)
def reset_password(user_id: int, db: Session = Depends(get_db), admin: User = Depends(auth.get_current_admin)):
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(404, f"User {user_id} not found")
    password = auth.generate_password()
    user.password_hash = auth.hash_password(password)
    db.commit()
    log_event("auth", f"Admin {admin.id} reset password for user {user_id}")
    return CreateUserResult(user=_user_out(user), password=password)


@router.delete("/users/{user_id}")
def delete_user(user_id: int, db: Session = Depends(get_db), admin: User = Depends(auth.get_current_admin)):
    if user_id == admin.id:
        raise HTTPException(422, "You can't delete your own account while logged in as it.")
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(404, f"User {user_id} not found")

    # Delete everything the user owns with the account, in the same commit.
    # Leaving rows behind would let the next account that SQLite gives this
    # id inherit them.
    profiles = db.query(Profile).filter(Profile.user_id == user_id).all()
    profile_ids = [p.id for p in profiles]
    deleted = {"profiles": len(profiles), "jobs": 0, "applications": 0, "linkedin_leads": 0}
    for profile in profiles:
        for key, count in profile_cleanup.delete_profile_rows(db, profile).items():
            deleted[key] += count
    db.delete(user)
    db.commit()
    for profile_id in profile_ids:
        profile_cleanup.remove_profile_files(profile_id)

    log_event(
        "auth",
        f"Admin {admin.id} deleted user {user_id} ('{user.phone}') and their data",
        " ".join(f"{key}={count}" for key, count in deleted.items()),
    )
    return {"ok": True, "deleted": deleted}
