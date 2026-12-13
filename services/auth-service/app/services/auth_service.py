import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.rate_limit import login_throttle
from app.core.security import (
    DUMMY_PASSWORD_HASH,
    create_access_token,
    hash_password,
    hash_refresh_token,
    new_refresh_token,
    verify_password,
)
from app.models import AuthAuditLog, RefreshToken, User
from app.repositories import token_repository, user_repository
from app.schemas.auth import AccountIn, AccountOut, MeOut, SignupIn, SignupOut, TokenOut, UserOut, UserSummary
from app.services import business_client

SIGN_IN_FAILED = AppError(401, "AUTH_INVALID", "Email or password is incorrect")
# Asked about for an unknown email, so every login attempt makes the same upstream call.
NO_SUCH_USER = uuid.UUID(int=0)


def _audit(db: Session, action: str, user_id: uuid.UUID | None, ip: str | None = None, **metadata) -> None:
    db.add(AuthAuditLog(user_id=user_id, action=action, ip=ip, metadata_=metadata))


def _issue_tokens(db: Session, user: User, role: str, family_id: uuid.UUID | None = None) -> TokenOut:
    settings = get_settings()
    refresh_token = new_refresh_token()
    db.add(
        RefreshToken(
            user_id=user.id,
            token_hash=hash_refresh_token(refresh_token),
            family_id=family_id or uuid.uuid4(),
            expires_at=datetime.now(UTC) + timedelta(days=settings.refresh_token_ttl_days),
        )
    )
    return TokenOut(
        access_token=create_access_token(str(user.id)),
        refresh_token=refresh_token,
        expires_in=settings.access_token_ttl_seconds,
        user=UserSummary(id=user.id, full_name=user.full_name, role=role),
    )


def login(db: Session, email: str, password: str, ip: str | None = None) -> TokenOut:
    # Keyed by email and IP: keyed by email alone, anyone could lock a colleague out on purpose.
    # Kong's per-IP limit on this route (gateway/kong.yml) covers one IP trying many emails.
    throttle_key = f"{email}|{ip}"
    if login_throttle.is_blocked(throttle_key):
        raise AppError(429, "RATE_LIMITED", "Too many failed attempts. Try again later")
    user = user_repository.get_by_email(db, email)
    password_ok = verify_password(password, user.password_hash if user else DUMMY_PASSWORD_HASH)
    # Asked whatever the password was: while business-service is down every attempt fails the same way,
    # so a 502 cannot tell an attacker that the password was right.
    access = business_client.get_access(user.id if user and user.is_active else NO_SUCH_USER)
    if not password_ok or not access["memberships"]:
        login_throttle.record_failure(email)
    # Asked only after the password matches, so a wrong password never reaches business-service.
    access = business_client.get_access(user.id) if user and password_ok and user.is_active else None
    if not access or not access["memberships"]:
        login_throttle.record_failure(throttle_key)
        _audit(db, "user.login_failed", user.id if user else None, ip, email=email)
        db.commit()
        raise SIGN_IN_FAILED
    login_throttle.clear(throttle_key)
    _audit(db, "user.login", user.id, ip)
    tokens = _issue_tokens(db, user, access["role"])
    db.commit()
    return tokens


def refresh(db: Session, refresh_token: str) -> TokenOut:
    row = token_repository.get_by_hash_for_update(db, hash_refresh_token(refresh_token))
    if row is None:
        raise AppError(401, "AUTH_REVOKED", "Session expired, please sign in again")

    now = datetime.now(UTC)
    # A revoked token coming back may mean it was stolen, so end the whole session.
    if row.revoked_at is not None:
        token_repository.revoke_family(db, row.family_id, now)
        _audit(db, "token.reuse", row.user_id)
        db.commit()
        raise AppError(401, "AUTH_REVOKED", "Session expired, please sign in again")
    if row.expires_at <= now:
        raise AppError(401, "AUTH_EXPIRED", "Session expired, please sign in again")

    user = user_repository.get_by_id(db, row.user_id)
    access = business_client.get_access(user.id) if user.is_active else None
    if not access or not access["memberships"]:
        token_repository.revoke_family(db, row.family_id, now)
        db.commit()
        raise AppError(401, "AUTH_REVOKED", "Session expired, please sign in again")

    row.revoked_at = now
    tokens = _issue_tokens(db, user, access["role"], row.family_id)
    db.commit()
    return tokens


def logout(db: Session, user: User, refresh_token: str, ip: str | None = None) -> None:
    row = token_repository.get_by_hash_for_update(db, hash_refresh_token(refresh_token))
    # Revokes the family, because a refresh just before logout leaves a newer token in it.
    if row is not None and row.user_id == user.id:
        token_repository.revoke_family(db, row.family_id, datetime.now(UTC))
        _audit(db, "user.logout", user.id, ip)
        db.commit()


def signup(db: Session, body: SignupIn, ip: str | None = None) -> SignupOut:
    # Open signup is safe because it only creates a new, empty company. It never joins an existing one.
    user = User(email=body.email, password_hash=hash_password(body.password), full_name=body.full_name)
    db.add(user)
    try:
        # Flushed, not committed: this checks the unique email, but the account is only kept if the
        # company is created too. Any later failure rolls it back with the session, so there is no
        # compensating delete to get wrong, and no account can be left without a company.
        db.flush()
    except IntegrityError:
        db.rollback()
        raise AppError(409, "CONFLICT", "An account with that email already exists") from None
    organization_id = business_client.create_workspace(user.id, body.company_name, body.industry or "General")
    _audit(db, "user.signup", user.id, ip)
    tokens = _issue_tokens(db, user, "admin")
    db.commit()
    return SignupOut(**tokens.model_dump(), organization_id=organization_id)


def find_or_create_account(db: Session, body: AccountIn) -> AccountOut:
    """For other services: password hashing stays here, in the one service that handles logins."""
    existing = user_repository.get_by_email(db, body.email)
    if existing:
        return AccountOut(id=existing.id, created=False)
    if not body.password or len(body.password) < 10:
        raise AppError(400, "VALIDATION_ERROR", "Password must be at least 10 characters")
    user = User(email=body.email, password_hash=hash_password(body.password), full_name=body.full_name)
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        # Two requests can race on the same email. The first one's account is the account.
        return AccountOut(id=user_repository.get_by_email(db, body.email).id, created=False)
    return AccountOut(id=user.id, created=True)


def delete_account(db: Session, user_id: uuid.UUID) -> None:
    """Compensation for another service: it created this account but could not finish its own step."""
    user = user_repository.get_by_id(db, user_id)
    if user is not None:
        db.delete(user)
        db.commit()


def lookup_users(db: Session, ids: list[uuid.UUID]) -> list[UserOut]:
    return [UserOut.model_validate(u) for u in user_repository.list_by_ids(db, ids)]


def me(user: User) -> MeOut:
    # The frontend picks the workspace from memberships, so X-Organization-Id does not apply here.
    access = business_client.get_access(user.id)
    if not access["memberships"]:
        raise AppError(401, "AUTH_INVALID", "Please sign in")
    return MeOut(id=user.id, email=user.email, full_name=user.full_name, **access)
