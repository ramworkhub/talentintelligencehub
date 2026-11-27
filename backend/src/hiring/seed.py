from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select

from hiring.core.config import Settings, get_settings
from hiring.core.security import FieldCipher, email_fingerprint, hash_password
from hiring.db import Database, get_database
from hiring.domain.models import Candidate, Organization, Requisition, SourceConnector, User

DEMO_PASSWORD = "Passw0rd!demo"

DEMO_JD = """We are hiring a Senior Java Full Stack Developer for a BFSI client in Hyderabad.

Required (must have):
- 5-8 years of hands-on Java development
- Spring Boot and Microservices in production
- AWS (EC2, S3, Lambda) experience
- Strong SQL and REST API design

Preferred (nice to have):
- Kafka event streaming
- Docker and Kubernetes
- Banking / BFSI domain exposure
- React or Angular on the front end

You will own services end to end, partner with QA and platform teams, and support
regulated production releases. Notice period up to 60 days preferred.
"""


def seed(db: Database | None = None, settings: Settings | None = None) -> dict[str, str]:
    db = db or get_database()
    settings = settings or get_settings()
    cipher = FieldCipher(settings.security.field_key)

    with db.session() as s:
        if s.scalar(select(func.count()).select_from(Organization)):
            return {"status": "already_seeded"}

        acme = Organization(id="org_acme", name="Acme Talent Partners", slug="acme", plan="internal")
        globex = Organization(id="org_globex", name="Globex Corporation", slug="globex", plan="enterprise")
        s.add_all([acme, globex])
        s.flush()

        users = [
            User(id="usr_admin", org_id=acme.id, email="admin@acme.example",
                 password_hash=hash_password(DEMO_PASSWORD), full_name="Asha Menon",
                 roles=["platform_admin", "ta_lead"]),
            User(id="usr_lead", org_id=acme.id, email="lead@acme.example",
                 password_hash=hash_password(DEMO_PASSWORD), full_name="Vikram Rao",
                 roles=["ta_lead"]),
            User(id="usr_recruiter", org_id=acme.id, email="recruiter@acme.example",
                 password_hash=hash_password(DEMO_PASSWORD), full_name="Priya Nair",
                 roles=["recruiter"]),
            User(id="usr_manager", org_id=acme.id, email="manager@acme.example",
                 password_hash=hash_password(DEMO_PASSWORD), full_name="Rahul Desai",
                 roles=["hiring_manager"]),
            User(id="usr_interviewer", org_id=acme.id, email="interviewer@acme.example",
                 password_hash=hash_password(DEMO_PASSWORD), full_name="Neha Kulkarni",
                 roles=["interviewer"]),
            User(id="usr_interviewer2", org_id=acme.id, email="interviewer2@acme.example",
                 password_hash=hash_password(DEMO_PASSWORD), full_name="Arjun Iyer",
                 roles=["interviewer"]),
            User(id="usr_auditor", org_id=acme.id, email="auditor@acme.example",
                 password_hash=hash_password(DEMO_PASSWORD), full_name="Meera Joshi",
                 roles=["auditor"]),
            User(id="usr_globex_admin", org_id=globex.id, email="admin@globex.example",
                 password_hash=hash_password(DEMO_PASSWORD), full_name="Globex Admin",
                 roles=["platform_admin", "ta_lead", "recruiter"]),
        ]
        s.add_all(users)
        s.flush()

        for key, cfg in settings.sourcing.connectors.items():
            for org in (acme, globex):
                s.add(
                    SourceConnector(
                        org_id=org.id,
                        key=key,
                        display_name=cfg.display_name,
                        mode=cfg.mode,
                        enabled=cfg.enabled,
                        quota_per_day=cfg.quota_per_day,
                        cost_per_profile=cfg.cost_per_profile,
                        health="ok" if cfg.mode == "simulated" else "unconfigured",
                        meta={},
                    )
                )

        requisitions = [
            Requisition(
                id="req_java_bfsi",
                org_id=acme.id,
                client="NorthBank",
                title="Senior Java Full Stack Developer",
                description=DEMO_JD,
                location="Hyderabad",
                work_mode="hybrid",
                min_experience=5,
                max_experience=8,
                positions=3,
                notice_preference=60,
                salary_min=2400000,
                salary_max=3400000,
                priority="high",
                hiring_manager_id="usr_manager",
                recruiter_id="usr_recruiter",
                created_by="usr_recruiter",
                status="draft",
                target_date=datetime.now(UTC) + timedelta(days=45),
            ),
            Requisition(
                id="req_data_eng",
                org_id=acme.id,
                client="NorthBank",
                title="Data Engineer",
                description=(
                    "Build batch and streaming pipelines for a banking data platform. "
                    "Must have Python, Spark, Airflow and SQL. Preferred: Snowflake, dbt, Kafka. "
                    "3-6 years experience, Bengaluru or remote."
                ),
                location="Bengaluru",
                work_mode="remote",
                min_experience=3,
                max_experience=6,
                positions=2,
                notice_preference=45,
                salary_min=1800000,
                salary_max=2600000,
                priority="normal",
                hiring_manager_id="usr_manager",
                recruiter_id="usr_recruiter",
                created_by="usr_lead",
                status="draft",
            ),
        ]
        s.add_all(requisitions)

        # A small pre-existing internal talent pool so the "internal" connector has history.
        pool = [
            ("Kavya Reddy", "kavya.reddy.pool@example.com", "Senior Java Engineer", 7.4, ["Java", "Spring Boot", "AWS"], "Hyderabad"),
            ("Sandeep Bhat", "sandeep.bhat.pool@example.com", "Backend Engineer", 5.2, ["Java", "Microservices", "Kafka"], "Pune"),
            ("Divya Menon", "divya.menon.pool@example.com", "Lead Engineer", 9.1, ["Java", "Spring Boot", "Kubernetes"], "Bengaluru"),
        ]
        for name, email, title, years, skills, city in pool:
            s.add(
                Candidate(
                    id=f"cand_pool_{email.split('@')[0].replace('.', '_')[:18]}",
                    org_id=acme.id,
                    full_name=name,
                    email_enc=cipher.encrypt(email),
                    email_hash=email_fingerprint(email),
                    location=city,
                    current_title=title,
                    current_employer="Internal Talent Pool",
                    total_experience=years,
                    relevant_experience=years,
                    notice_days=30,
                    skills=skills,
                    domains=["BFSI"],
                    consent={"purpose": "recruitment", "basis": "past_application", "channel": "email",
                             "granted_at": "2025-06-01T00:00:00Z"},
                    profile={"source": "internal_pool"},
                )
            )

        s.flush()
        return {"status": "seeded", "orgs": 2, "users": len(users), "requisitions": len(requisitions)}


if __name__ == "__main__":  # pragma: no cover
    print(seed())
