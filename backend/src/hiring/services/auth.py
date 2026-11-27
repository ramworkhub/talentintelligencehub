from __future__ import annotations

from sqlalchemy import select

from hiring.core.config import Settings
from hiring.core.errors import Unauthorized
from hiring.core.security import Principal, create_access_token, verify_password
from hiring.db import Database
from hiring.domain.models import Organization, User
from hiring.services import audit


class AuthService:
    def __init__(self, db: Database, settings: Settings) -> None:
        self._db = db
        self._settings = settings

    def login(self, *, email: str, password: str, org_slug: str | None = None) -> tuple[Principal, str, dict]:
        with self._db.session() as s:
            query = select(User).where(User.email == email.lower().strip(), User.is_active.is_(True))
            if org_slug:
                org = s.scalar(select(Organization).where(Organization.slug == org_slug))
                if org is None:
                    raise Unauthorized("invalid credentials")
                query = query.where(User.org_id == org.id)
            users = list(s.scalars(query))
            user = next((u for u in users if verify_password(password, u.password_hash)), None)
            if user is None:
                raise Unauthorized("invalid credentials")
            org = s.get(Organization, user.org_id)
            principal = Principal(
                user_id=user.id,
                org_id=user.org_id,
                email=user.email,
                roles=tuple(user.roles or []),
                name=user.full_name,
            )
            token = create_access_token(
                principal,
                self._settings.security.jwt_secret,
                self._settings.security.jwt_algorithm,
                self._settings.security.access_token_minutes,
            )
            audit.record(
                s,
                org_id=user.org_id,
                action="auth.login",
                entity_type="user",
                entity_id=user.id,
                actor_id=user.id,
                meta={"org": org.slug if org else None},
            )
            return principal, token, {
                "name": user.full_name,
                "designation": user.designation,
                "email": user.email,
            }
