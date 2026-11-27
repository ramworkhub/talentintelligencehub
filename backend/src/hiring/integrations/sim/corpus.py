"""Deterministic synthetic talent corpus used by every simulated connector.

The corpus is generated from a seed, so runs, tests, and demos are reproducible and no real
personal data is ever involved.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field, replace
from functools import lru_cache
from typing import Any

FIRST_NAMES = [
    "Aarav", "Vivaan", "Aditya", "Vihaan", "Arjun", "Sai", "Reyansh", "Krishna", "Ishaan", "Rohan",
    "Ananya", "Diya", "Aadhya", "Saanvi", "Meera", "Anika", "Navya", "Riya", "Kavya", "Sneha",
    "Rahul", "Karthik", "Pooja", "Neha", "Vikram", "Sandeep", "Divya", "Priya", "Manish", "Nitin",
]
LAST_NAMES = [
    "Sharma", "Verma", "Reddy", "Rao", "Nair", "Iyer", "Patel", "Mehta", "Kulkarni", "Joshi",
    "Gupta", "Singh", "Chowdhury", "Menon", "Pillai", "Desai", "Bhat", "Kapoor", "Malhotra", "Das",
]
CITIES = ["Hyderabad", "Bengaluru", "Pune", "Chennai", "Mumbai", "Noida", "Gurugram", "Kolkata"]
EMPLOYERS = [
    "Infosys", "TCS", "Wipro", "Cognizant", "Accenture", "Capgemini", "HCL", "LTIMindtree",
    "Mphasis", "Persistent", "Zensar", "Virtusa", "Hexaware", "Mindtree", "Sutherland",
]
SENIORITY = ["Software Engineer", "Senior Software Engineer", "Lead Engineer", "Technical Lead",
             "Principal Engineer", "Engineering Manager"]
DOMAINS = ["BFSI", "Banking", "Insurance", "Retail", "Healthcare", "Telecom", "Manufacturing", "Logistics"]

SKILL_FAMILIES: dict[str, list[str]] = {
    "java": ["Java", "Spring Boot", "Microservices", "Hibernate", "REST", "Kafka", "AWS", "Docker",
             "Kubernetes", "JUnit", "SQL", "PostgreSQL"],
    "python": ["Python", "FastAPI", "Django", "Pandas", "Airflow", "PostgreSQL", "Redis", "AWS",
               "Docker", "Kubernetes", "Celery", "pytest"],
    "data": ["Python", "Spark", "Airflow", "Snowflake", "dbt", "Kafka", "SQL", "Tableau", "AWS",
             "Databricks", "Pandas", "Redshift"],
    "frontend": ["React", "TypeScript", "Next.js", "Redux", "Tailwind", "GraphQL", "Jest", "HTML",
                 "CSS", "Node.js", "Webpack", "Accessibility"],
    "devops": ["AWS", "Terraform", "Kubernetes", "Docker", "Jenkins", "Linux", "Ansible", "Prometheus",
               "Grafana", "GitHub Actions", "Python", "Bash"],
    "qa": ["Selenium", "Java", "TestNG", "Cucumber", "API Testing", "Postman", "Jenkins", "SQL",
           "Playwright", "Jira", "Python", "CI/CD"],
}

TITLE_BY_FAMILY = {
    "java": ["Java Developer", "Java Full Stack Developer", "Backend Engineer", "Senior Java Engineer"],
    "python": ["Python Developer", "Backend Engineer", "Platform Engineer", "Senior Python Engineer"],
    "data": ["Data Engineer", "Senior Data Engineer", "Analytics Engineer", "Big Data Engineer"],
    "frontend": ["Frontend Developer", "React Developer", "Senior Frontend Engineer", "UI Engineer"],
    "devops": ["DevOps Engineer", "SRE", "Platform Engineer", "Cloud Engineer"],
    "qa": ["QA Engineer", "SDET", "Automation Test Engineer", "Senior QA Engineer"],
}

CONNECTORS = ["naukri", "linkedin", "indeed", "internal", "referrals"]


@dataclass(slots=True)
class SyntheticProfile:
    external_id: str
    connector: str
    full_name: str
    email: str
    phone: str
    location: str
    current_title: str
    current_employer: str
    total_experience: float
    relevant_experience: float
    notice_days: int
    current_ctc: int
    expected_ctc: int
    skills: list[str]
    domains: list[str]
    education: list[dict[str, Any]]
    resume_text: str
    family: str
    seniority: str
    meta: dict[str, Any] = field(default_factory=dict)


def _resume(p: SyntheticProfile, rng: random.Random) -> str:
    skills = ", ".join(p.skills[:8])
    previous = rng.choice(EMPLOYERS)
    summary = (
        f"{p.total_experience:.1f} years of experience building and operating {p.family} systems "
        f"for {p.domains[0]} clients. Hands-on across {skills}."
    )
    achievements = rng.sample(
        [
            "Reduced API p95 latency by 38% by introducing caching and query tuning.",
            "Led a 5-engineer squad delivering a regulated payments module on schedule.",
            "Migrated 40+ services to Kubernetes with zero-downtime cutover.",
            "Built CI/CD pipeline cutting release cycle from 2 weeks to 2 days.",
            "Designed event-driven reconciliation processing 1.2M records daily.",
            "Introduced contract testing that reduced integration defects by 45%.",
        ],
        3,
    )
    return f"""{p.full_name.upper()}
{p.current_title} | {p.location} | {p.total_experience:.1f} years
Email: {p.email} | Phone: {p.phone}

SUMMARY
{summary}

CORE SKILLS
{skills}

EXPERIENCE
{p.current_title}, {p.current_employer} ({2026 - max(1, int(p.relevant_experience) // 3)} - Present)
- {achievements[0]}
- {achievements[1]}

{p.family.title()} Engineer, {previous} ({2016 + rng.randint(0, 3)} - {2026 - max(1, int(p.relevant_experience) // 3)})
- {achievements[2]}
- Delivered features across {', '.join(p.domains[:2])} domain engagements.

EDUCATION
B.Tech in Computer Science, {rng.choice(['JNTU', 'Anna University', 'VTU', 'Pune University', 'NIT Trichy'])}, {2012 + rng.randint(0, 4)}

NOTICE PERIOD
{p.notice_days} days

PREFERRED LOCATION
{p.location}
"""


def _make_profile(idx: int, family: str, connector: str, rng: random.Random) -> SyntheticProfile:
    first = rng.choice(FIRST_NAMES)
    last = rng.choice(LAST_NAMES)
    name = f"{first} {last}"
    exp = round(rng.uniform(2.0, 14.0), 1)
    seniority = SENIORITY[min(len(SENIORITY) - 1, int(exp // 2.6))]
    skills = rng.sample(SKILL_FAMILIES[family], k=min(len(SKILL_FAMILIES[family]), rng.randint(5, 9)))
    domains = rng.sample(DOMAINS, k=rng.randint(1, 2))
    city = rng.choice(CITIES)
    notice = rng.choice([15, 30, 30, 45, 60, 60, 90])
    ctc = int(exp * rng.uniform(2.2, 3.4) * 100000 / 100000) * 100000
    profile = SyntheticProfile(
        external_id=f"{connector[:2].upper()}-{100000 + idx}",
        connector=connector,
        full_name=name,
        email=f"{first.lower()}.{last.lower()}{idx}@example.com",
        phone=f"+91 9{rng.randint(100000000, 899999999)}",
        location=city,
        current_title=rng.choice(TITLE_BY_FAMILY[family]),
        current_employer=rng.choice(EMPLOYERS),
        total_experience=exp,
        relevant_experience=max(1.0, round(exp * rng.uniform(0.65, 1.0), 1)),
        notice_days=notice,
        current_ctc=ctc,
        expected_ctc=int(ctc * rng.uniform(1.25, 1.55)),
        skills=skills,
        domains=domains,
        education=[{"degree": "B.Tech", "field": "Computer Science",
                    "institution": rng.choice(["JNTU", "Anna University", "VTU", "NIT Trichy"]),
                    "year": 2012 + rng.randint(0, 4)}],
        resume_text="",
        family=family,
        seniority=seniority,
        meta={"last_active_days": rng.randint(1, 90), "open_to_work": rng.random() > 0.25},
    )
    profile.resume_text = _resume(profile, rng)
    return profile


@lru_cache(maxsize=8)
def build_corpus(seed: int = 42, size: int = 160) -> tuple[SyntheticProfile, ...]:
    """Corpus with deliberate cross-connector duplicates to exercise identity resolution."""
    rng = random.Random(seed)
    families = list(SKILL_FAMILIES)
    profiles: list[SyntheticProfile] = []
    for i in range(size):
        family = families[i % len(families)]
        # 78% single-source; the rest appear on 2-3 connectors (same person, different ext id)
        if i % 9 == 0:
            connectors = ["linkedin", "naukri"]
        elif i % 7 == 0:
            connectors = ["naukri", "indeed", "internal"]
        else:
            connectors = [rng.choice(CONNECTORS)]
        base = _make_profile(i, family, connectors[0], rng)
        for j, connector in enumerate(connectors):
            clone = replace(
                base,
                connector=connector,
                external_id=f"{connector[:2].upper()}-{100000 + i}-{j}",
            )
            profiles.append(clone)
    return tuple(profiles)


def corpus_stats(seed: int = 42) -> dict[str, int]:
    corpus = build_corpus(seed)
    counts: dict[str, int] = {}
    for p in corpus:
        counts[p.connector] = counts.get(p.connector, 0) + 1
    return counts
