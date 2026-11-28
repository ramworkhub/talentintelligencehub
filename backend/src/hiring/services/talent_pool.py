from __future__ import annotations

import re
from typing import Any

from sqlalchemy import func, select

from hiring.core.config import Settings
from hiring.core.errors import ValidationFailed
from hiring.core.security import FieldCipher, Principal, email_fingerprint
from hiring.db import Database
from hiring.domain.models import Requisition, TalentPoolEntry
from hiring.integrations.ports import ProfileDraft, SearchQuery
from hiring.services import audit

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_TRUE = {"1", "true", "yes", "y"}


def _clean(value: Any) -> str:
    return "" if value is None else str(value).strip()


def _skills(value: Any) -> list[str]:
    if isinstance(value, list):
        raw = [str(item) for item in value]
    else:
        raw = re.split(r"[;,|]", _clean(value))
    seen: list[str] = []
    for item in raw:
        skill = item.strip()
        if skill and skill.lower() not in {s.lower() for s in seen}:
            seen.append(skill)
    return seen


def _float(value: Any, default: float = 0.0) -> float:
    try:
        return float(str(value).strip())
    except (TypeError, ValueError):
        return default


def _int(value: Any, default: int = 30) -> int:
    try:
        return int(float(str(value).strip()))
    except (TypeError, ValueError):
        return default


class TalentPoolService:
    """CSV/manual sourcing. Rows become candidates only when a requisition sources them."""

    def __init__(self, db: Database, settings: Settings) -> None:
        self._db = db
        self._settings = settings
        self._cipher = FieldCipher(settings.security.field_key)

    # ------------------------------------------------------------------ import
    def import_rows(
        self, principal: Principal, rows: list[dict[str, Any]], *, ip: str | None = None
    ) -> dict[str, Any]:
        principal.require("requisition:update")
        if not rows:
            raise ValidationFailed("no rows supplied")
        if len(rows) > 5000:
            raise ValidationFailed("import at most 5000 rows per upload")
        imported = updated = 0
        errors: list[dict[str, Any]] = []
        with self._db.session() as s:
            seen_hashes: set[str] = set()
            for index, row in enumerate(rows, start=1):
                name = _clean(row.get("full_name") or row.get("name"))
                email = _clean(row.get("email")).lower()
                if not email or not _EMAIL.match(email):
                    errors.append({"row": index, "reason": "missing or invalid email", "name": name})
                    continue
                fingerprint = email_fingerprint(email)
                if fingerprint in seen_hashes:
                    errors.append({"row": index, "reason": "duplicate email in upload", "name": name})
                    continue
                seen_hashes.add(fingerprint)
                existing = s.scalar(
                    select(TalentPoolEntry).where(
                        TalentPoolEntry.org_id == principal.org_id,
                        TalentPoolEntry.email_hash == fingerprint,
                    )
                )
                skills = _skills(row.get("skills"))
                domains = _skills(row.get("domains") or row.get("domain"))
                resume = _clean(row.get("resume_text") or row.get("resume"))
                if not resume:
                    title = _clean(row.get("current_title") or row.get("title"))
                    employer = _clean(row.get("current_employer") or row.get("employer") or row.get("company"))
                    years = _float(row.get("total_experience") or row.get("experience"))
                    bits = [name, f"{title} at {employer}".strip(" at") if title or employer else ""]
                    if years:
                        bits.append(f"{years:g} years of experience")
                    if skills:
                        bits.append("Skills: " + ", ".join(skills))
                    if domains:
                        bits.append("Domains: " + ", ".join(domains))
                    resume = "\n".join(bit for bit in bits if bit)
                values = {
                    "full_name": name or email.split("@")[0],
                    "email_enc": self._cipher.encrypt(email),
                    "phone_enc": self._cipher.encrypt(_clean(row.get("phone"))) if _clean(row.get("phone")) else None,
                    "location": _clean(row.get("location")),
                    "current_title": _clean(row.get("current_title") or row.get("title")),
                    "current_employer": _clean(row.get("current_employer") or row.get("employer") or row.get("company")),
                    "total_experience": _float(row.get("total_experience") or row.get("experience")),
                    "notice_days": _int(row.get("notice_days") or row.get("notice"), 30),
                    "skills": skills,
                    "domains": domains,
                    "resume_text": resume,
                    "source_label": _clean(row.get("source"))[:80] or "csv_upload",
                }
                if existing is None:
                    s.add(
                        TalentPoolEntry(
                            org_id=principal.org_id,
                            email_hash=fingerprint,
                            created_by=principal.user_id,
                            **values,
                        )
                    )
                    imported += 1
                else:
                    for key, value in values.items():
                        setattr(existing, key, value)
                    updated += 1
            audit.record(
                s,
                org_id=principal.org_id,
                action="talent_pool.imported",
                entity_type="talent_pool",
                entity_id=f"{principal.org_id}:manual",
                actor_id=principal.user_id,
                after={"imported": imported, "updated": updated, "errors": len(errors)},
                ip=ip,
            )
            total = s.scalar(
                select(func.count())
                .select_from(TalentPoolEntry)
                .where(TalentPoolEntry.org_id == principal.org_id)
            ) or 0
        return {
            "imported": imported,
            "updated": updated,
            "skipped": len(errors),
            "errors": errors[:50],
            "pool_size": int(total),
        }

    # ------------------------------------------------------------------ views
    def summary(self, principal: Principal) -> dict[str, Any]:
        principal.require("candidate:read")
        with self._db.session() as s:
            rows = list(
                s.scalars(
                    select(TalentPoolEntry)
                    .where(TalentPoolEntry.org_id == principal.org_id)
                    .order_by(TalentPoolEntry.created_at.desc())
                    .limit(50)
                )
            )
            total = s.scalar(
                select(func.count())
                .select_from(TalentPoolEntry)
                .where(TalentPoolEntry.org_id == principal.org_id)
            ) or 0
        return {
            "total": int(total),
            "items": [
                {
                    "id": row.id,
                    "name": row.full_name,
                    "title": row.current_title,
                    "location": row.location,
                    "experience": row.total_experience,
                    "skills": row.skills,
                    "source": row.source_label,
                    "created_at": row.created_at.isoformat() if row.created_at else None,
                }
                for row in rows
            ],
            "note": "Uploads are searchable by every requisition through the manual channel.",
        }

    # ------------------------------------------------------------------ adapter
    def drafts_for(self, query: SearchQuery) -> list[ProfileDraft]:
        """Loader used by the `manual` source adapter. Scoped to the requisition's organisation."""
        with self._db.session() as s:
            requisition = s.get(Requisition, query.requisition_id)
            if requisition is None:
                return []
            rows = list(
                s.scalars(
                    select(TalentPoolEntry)
                    .where(TalentPoolEntry.org_id == requisition.org_id)
                    .order_by(TalentPoolEntry.created_at.desc())
                    .limit(1000)
                )
            )
            return [
                ProfileDraft(
                    external_id=row.id,
                    full_name=row.full_name,
                    email=self._cipher.decrypt(row.email_enc) or "",
                    phone=self._cipher.decrypt(row.phone_enc) or "",
                    location=row.location,
                    current_title=row.current_title,
                    current_employer=row.current_employer,
                    total_experience=row.total_experience,
                    relevant_experience=row.total_experience,
                    notice_days=row.notice_days,
                    skills=list(row.skills or []),
                    domains=list(row.domains or []),
                    education=[],
                    resume_text=row.resume_text,
                    consent={
                        "purpose": "recruitment",
                        "channel": "manual_upload",
                        "basis": "recruiter_upload",
                    },
                    meta={"source": "manual", "pool_entry_id": row.id, "source_label": row.source_label},
                )
                for row in rows
            ]
