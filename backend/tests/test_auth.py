"""Password hashing, JWT handling, the login flow, and route protection."""
from datetime import datetime, timedelta, timezone

import jwt
import pytest

from app import auth, config
from conftest import FAKE_PASSWORD, auth_headers


# --- Password hashing -------------------------------------------------------
def test_hash_password_is_salted_and_verifies():
    first = auth.hash_password("fake-secret-1")
    second = auth.hash_password("fake-secret-1")

    assert first != "fake-secret-1"
    assert first != second  # random salt per hash
    assert auth.verify_password("fake-secret-1", first)
    assert auth.verify_password("fake-secret-1", second)


def test_verify_password_rejects_wrong_password():
    hashed = auth.hash_password("fake-secret-1")
    assert not auth.verify_password("fake-secret-2", hashed)
    assert not auth.verify_password("", hashed)


def test_verify_password_returns_false_for_malformed_hash():
    assert auth.verify_password("anything", "not-a-bcrypt-hash") is False


def test_generate_password_length_and_alphabet():
    password = auth.generate_password(16)
    assert len(password) == 16
    assert password.isalnum()
    assert auth.generate_password() != auth.generate_password()


# --- JWT -------------------------------------------------------------------
def test_create_token_carries_user_id_role_and_expiry(make_user):
    user = make_user("fake-0001", role="admin")
    payload = jwt.decode(auth.create_token(user), config.JWT_SECRET_KEY, algorithms=[config.JWT_ALGORITHM])

    assert payload["sub"] == str(user.id)
    assert payload["role"] == "admin"
    assert abs(payload["iat"] - datetime.now(timezone.utc).timestamp()) < 60
    expires = datetime.fromtimestamp(payload["exp"], tz=timezone.utc)
    expected = datetime.now(timezone.utc) + timedelta(hours=config.JWT_EXPIRES_HOURS)
    assert abs((expires - expected).total_seconds()) < 60


def _token(user_id, *, key=None, exp_delta=timedelta(hours=1), algorithm="HS256", **claims):
    now = datetime.now(timezone.utc)
    payload = {"sub": str(user_id), "role": "user", "iat": now.timestamp(), "exp": now + exp_delta, **claims}
    payload = {k: v for k, v in payload.items() if v is not None}
    return jwt.encode(payload, key or config.JWT_SECRET_KEY, algorithm=algorithm)


def _me(client, token):
    return client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})


def test_valid_token_authenticates(client, make_user):
    user = make_user("fake-0002")
    response = client.get("/auth/me", headers=auth_headers(user))
    assert response.status_code == 200
    assert response.json()["id"] == user.id
    assert response.json()["phone"] == "fake-0002"


def test_missing_token_is_401(client):
    assert client.get("/auth/me").status_code == 401


@pytest.mark.parametrize(
    "header",
    [
        "Bearer not-a-jwt",
        "Bearer ",
        "Basic ZmFrZTpmYWtl",
    ],
)
def test_malformed_authorization_header_is_401(client, make_user, header):
    make_user("fake-0003")
    assert client.get("/auth/me", headers={"Authorization": header}).status_code == 401


def test_expired_token_is_401(client, make_user):
    user = make_user("fake-0004")
    token = _token(user.id, exp_delta=timedelta(seconds=-5))
    response = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401
    assert "expired" in response.json()["detail"].lower()


def test_token_signed_with_another_key_is_401(client, make_user):
    user = make_user("fake-0005")
    token = _token(user.id, key="fake-attacker-key-that-is-long-enough-for-hs256")
    assert client.get("/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_tampered_payload_is_401(client, make_user):
    """Swap the payload of a genuine token for one claiming another user."""
    victim = make_user("fake-0006")
    attacker = make_user("fake-0007")
    genuine = auth.create_token(attacker)
    forged_payload = _token(victim.id, key="fake-other-key-that-is-long-enough-for-hs256").split(".")[1]
    header, _payload, signature = genuine.split(".")
    forged = ".".join([header, forged_payload, signature])

    assert client.get("/auth/me", headers={"Authorization": f"Bearer {forged}"}).status_code == 401


def test_unsigned_alg_none_token_is_401(client, make_user):
    user = make_user("fake-0008")
    token = jwt.encode(
        {"sub": str(user.id), "role": "admin", "exp": datetime.now(timezone.utc) + timedelta(hours=1)},
        key=None,
        algorithm="none",
    )
    assert client.get("/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_token_without_iat_is_401(client, make_user):
    user = make_user("fake-0040")
    assert _me(client, _token(user.id, iat=None)).status_code == 401


def test_token_issued_before_the_account_was_created_is_401(client, make_user):
    user = make_user("fake-0041")
    created = user.created_at.replace(tzinfo=timezone.utc)  # stored naive, in UTC
    before = (created - timedelta(seconds=1)).timestamp()
    assert _me(client, _token(user.id, iat=before)).status_code == 401
    assert _me(client, _token(user.id, iat=created.timestamp())).status_code == 200  # boundary: same instant


def test_token_issued_in_the_same_second_after_creation_is_accepted(client, make_user):
    """iat keeps sub-second precision, so a login right after creation works."""
    user = make_user("fake-0042")
    created = user.created_at.replace(tzinfo=timezone.utc)
    assert _me(client, _token(user.id, iat=(created + timedelta(microseconds=1)).timestamp())).status_code == 200


@pytest.mark.parametrize("iat", ["yesterday", [1]])
def test_non_numeric_iat_is_401(client, make_user, iat):
    user = make_user("fake-0043")
    assert _me(client, _token(user.id, iat=iat)).status_code == 401


@pytest.mark.parametrize("sub", [None, "abc", "", "1.5", "-1", "0", " 1", "\u00b2", "\u0661", "99999999999999999999999"])
def test_missing_or_bad_sub_is_401_not_500(client, make_user, sub):
    make_user("fake-0044")
    now = datetime.now(timezone.utc)
    payload = {"role": "admin", "iat": now.timestamp(), "exp": now + timedelta(hours=1)}
    if sub is not None:
        payload["sub"] = sub
    token = jwt.encode(payload, config.JWT_SECRET_KEY, algorithm=config.JWT_ALGORITHM)
    assert _me(client, token).status_code == 401


def test_token_for_deleted_user_is_401(client, db, make_user):
    user = make_user("fake-0009")
    headers = auth_headers(user)
    db.delete(user)
    db.commit()
    assert client.get("/auth/me", headers=headers).status_code == 401


# --- Login endpoint ---------------------------------------------------------
def test_login_returns_a_working_token(client, make_user):
    user = make_user("fake-0010")
    response = client.post("/auth/login", json={"phone": " fake-0010 ", "password": FAKE_PASSWORD})
    assert response.status_code == 200
    body = response.json()
    assert body["user"]["id"] == user.id
    assert "password_hash" not in body["user"]

    me = client.get("/auth/me", headers={"Authorization": f"Bearer {body['token']}"})
    assert me.status_code == 200
    assert me.json()["id"] == user.id


@pytest.mark.parametrize(
    "phone,password",
    [
        ("fake-0011", "wrong-fake-password"),
        ("fake-unknown", FAKE_PASSWORD),
        ("fake-0011", ""),
    ],
)
def test_login_rejects_bad_credentials_with_the_same_message(client, make_user, phone, password):
    make_user("fake-0011")
    response = client.post("/auth/login", json={"phone": phone, "password": password})
    assert response.status_code == 401
    assert response.json()["detail"] == "Incorrect phone or password"


def test_health_is_public(client):
    assert client.get("/health").status_code == 200


# --- Every data route requires a token ----------------------------------------
PROTECTED_ROUTES = [
    ("GET", "/auth/me", None),
    ("GET", "/profiles", None),
    ("GET", "/profiles/active", None),
    ("GET", "/profiles/1", None),
    ("PUT", "/profiles/1", {}),
    ("POST", "/profiles/1/activate", None),
    ("POST", "/profiles/1/reanalyze", None),
    ("DELETE", "/profiles/1", None),
    ("GET", "/profiles/1/personal-info", None),
    ("PUT", "/profiles/1/personal-info", {}),
    ("POST", "/scrape", None),
    ("POST", "/match", None),
    ("GET", "/jobs", None),
    ("GET", "/jobs-count", None),
    ("GET", "/stats", None),
    ("GET", "/jobs/1", None),
    ("PATCH", "/jobs/1/status", {"status": "skipped"}),
    ("POST", "/jobs/1/generate", None),
    ("GET", "/jobs/1/application", None),
    ("PUT", "/jobs/1/application", {}),
    ("GET", "/export/jobs.xlsx", None),
    ("GET", "/apply/status", None),
    ("GET", "/apply/1/preview", None),
    ("POST", "/apply/1/confirm", {"fields": {}}),
    ("POST", "/jobs/1/mark-applied", None),
    ("GET", "/admin/users", None),
    ("POST", "/admin/users", {"phone": "fake-new"}),
    ("POST", "/admin/users/1/reset-password", None),
    ("DELETE", "/admin/users/1", None),
]


@pytest.mark.parametrize("method,path,body", PROTECTED_ROUTES)
def test_protected_routes_reject_missing_token(client, method, path, body):
    response = client.request(method, path, json=body)
    assert response.status_code == 401, response.text


@pytest.mark.parametrize("method,path,body", PROTECTED_ROUTES)
def test_protected_routes_reject_invalid_token(client, method, path, body):
    response = client.request(method, path, json=body, headers={"Authorization": "Bearer fake.invalid.token"})
    assert response.status_code == 401, response.text


def test_upload_requires_token(client):
    response = client.post("/profiles/upload", files={"file": ("resume.pdf", b"%PDF-fake", "application/pdf")})
    assert response.status_code == 401


# --- Admin-only routes --------------------------------------------------------
ADMIN_ROUTES = [
    ("GET", "/admin/users", None),
    ("POST", "/admin/users", {"phone": "fake-created-by-non-admin"}),
    ("POST", "/admin/users/{other}/reset-password", None),
    ("DELETE", "/admin/users/{other}", None),
]


@pytest.mark.parametrize("method,path,body", ADMIN_ROUTES)
def test_admin_routes_reject_non_admin(client, db, make_user, method, path, body):
    regular = make_user("fake-0020")
    other = make_user("fake-0021")
    original_hash = other.password_hash

    response = client.request(method, path.format(other=other.id), json=body, headers=auth_headers(regular))

    assert response.status_code == 403
    db.expire_all()
    assert db.get(type(other), other.id) is not None
    assert db.get(type(other), other.id).password_hash == original_hash
    assert db.query(type(other)).filter_by(phone="fake-created-by-non-admin").count() == 0


def test_admin_can_create_user_who_can_then_log_in(client, make_user):
    admin = make_user("fake-admin", role="admin")
    response = client.post(
        "/admin/users", json={"phone": "fake-0030", "display_name": "Fake New"}, headers=auth_headers(admin)
    )
    assert response.status_code == 200
    created = response.json()
    assert created["user"]["role"] == "user"

    login = client.post("/auth/login", json={"phone": "fake-0030", "password": created["password"]})
    assert login.status_code == 200


def test_admin_create_user_validation(client, make_user):
    admin = make_user("fake-admin", role="admin")
    make_user("fake-0031")
    headers = auth_headers(admin)

    assert client.post("/admin/users", json={"phone": "   "}, headers=headers).status_code == 422
    assert client.post("/admin/users", json={"phone": "fake-0031"}, headers=headers).status_code == 409
    assert client.post("/admin/users", json={"phone": "fake-0032", "role": "root"}, headers=headers).status_code == 422


def test_admin_reset_password_invalidates_old_password(client, make_user):
    admin = make_user("fake-admin", role="admin")
    user = make_user("fake-0033")
    response = client.post(f"/admin/users/{user.id}/reset-password", headers=auth_headers(admin))
    assert response.status_code == 200
    new_password = response.json()["password"]

    assert client.post("/auth/login", json={"phone": "fake-0033", "password": FAKE_PASSWORD}).status_code == 401
    assert client.post("/auth/login", json={"phone": "fake-0033", "password": new_password}).status_code == 200


def test_admin_cannot_delete_own_account(client, make_user):
    admin = make_user("fake-admin", role="admin")
    assert client.delete(f"/admin/users/{admin.id}", headers=auth_headers(admin)).status_code == 422
