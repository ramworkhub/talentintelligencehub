"""Skill taxonomy and text utilities shared by intake, parsing, matching and screening.

Deterministic by design: the same resume always yields the same structured profile. An LLM may
enrich phrasing, never the canonical facts.
"""

from __future__ import annotations

import re
from typing import Iterable

CANONICAL: dict[str, list[str]] = {
    "Java": ["java", "core java", "java 8", "java 11", "java 17"],
    "Spring Boot": ["spring boot", "springboot", "spring-boot"],
    "Microservices": ["microservices", "micro services", "service mesh"],
    "AWS": ["aws", "amazon web services", "ec2", "lambda", "s3"],
    "Azure": ["azure", "microsoft azure"],
    "GCP": ["gcp", "google cloud"],
    "Docker": ["docker", "containerization", "containers"],
    "Kubernetes": ["kubernetes", "k8s", "eks", "aks", "gke"],
    "Kafka": ["kafka", "event streaming"],
    "RabbitMQ": ["rabbitmq"],
    "PostgreSQL": ["postgresql", "postgres", "psql"],
    "MySQL": ["mysql"],
    "SQL": ["sql", "ansi sql"],
    "Redis": ["redis"],
    "Python": ["python", "python3"],
    "FastAPI": ["fastapi", "fast api"],
    "Django": ["django"],
    "Flask": ["flask"],
    "Pandas": ["pandas"],
    "Airflow": ["airflow", "apache airflow"],
    "Spark": ["spark", "pyspark", "apache spark"],
    "Snowflake": ["snowflake"],
    "dbt": ["dbt"],
    "Databricks": ["databricks"],
    "Redshift": ["redshift"],
    "Tableau": ["tableau"],
    "React": ["react", "reactjs", "react.js"],
    "TypeScript": ["typescript", "ts"],
    "JavaScript": ["javascript", "js", "es6"],
    "Next.js": ["next.js", "nextjs"],
    "Node.js": ["node.js", "nodejs", "node"],
    "GraphQL": ["graphql"],
    "Redux": ["redux", "zustand"],
    "Tailwind": ["tailwind", "tailwindcss"],
    "HTML": ["html", "html5"],
    "CSS": ["css", "css3", "sass"],
    "Jest": ["jest", "vitest"],
    "Playwright": ["playwright"],
    "Selenium": ["selenium", "webdriver"],
    "Cypress": ["cypress"],
    "TestNG": ["testng"],
    "JUnit": ["junit"],
    "Cucumber": ["cucumber", "bdd"],
    "Terraform": ["terraform", "iac"],
    "Ansible": ["ansible"],
    "Jenkins": ["jenkins"],
    "GitHub Actions": ["github actions", "gh actions"],
    "Linux": ["linux", "unix", "bash"],
    "Prometheus": ["prometheus"],
    "Grafana": ["grafana"],
    "OpenTelemetry": ["opentelemetry", "otel"],
    "Hibernate": ["hibernate", "jpa"],
    "REST": ["rest", "restful", "rest api", "rest apis"],
    "gRPC": ["grpc", "protobuf"],
    "CI/CD": ["ci/cd", "cicd", "continuous integration", "continuous delivery"],
    "Agile": ["agile", "scrum", "kanban"],
    "System Design": ["system design", "architecture", "distributed systems"],
    "Unit Testing": ["unit testing", "tdd", "test driven"],
    "API Testing": ["api testing", "postman", "rest assured"],
    "Machine Learning": ["machine learning", "ml", "scikit-learn"],
    "LLM": ["llm", "large language model", "genai", "generative ai", "rag"],
    "Vector Database": ["pgvector", "qdrant", "pinecone", "weaviate", "vector database"],
    "Celery": ["celery"],
    "pytest": ["pytest"],
    "Jira": ["jira"],
    "Accessibility": ["accessibility", "a11y", "wcag"],
}

ALIASES: dict[str, str] = {alias: canonical for canonical, aliases in CANONICAL.items() for alias in aliases}

DOMAIN_ALIASES: dict[str, str] = {
    "bfsi": "BFSI",
    "banking": "Banking",
    "financial services": "BFSI",
    "payments": "BFSI",
    "insurance": "Insurance",
    "retail": "Retail",
    "e-commerce": "Retail",
    "healthcare": "Healthcare",
    "telecom": "Telecom",
    "manufacturing": "Manufacturing",
    "logistics": "Logistics",
}

STOPWORDS = {
    "and", "the", "with", "for", "from", "that", "this", "you", "your", "our", "will", "have", "has",
    "are", "was", "were", "been", "being", "not", "but", "all", "any", "can", "into", "over", "under",
    "across", "within", "using", "use", "used", "work", "working", "team", "teams", "role", "years",
    "experience", "strong", "good", "excellent", "ability", "including", "etc", "plus", "must",
    "should", "would", "about", "who", "what", "when", "where", "how", "its", "their", "them",
}


def normalize_skill(raw: str) -> str:
    key = raw.strip().lower().rstrip(".,;")
    return ALIASES.get(key, raw.strip())


def extract_skills(text: str) -> list[str]:
    lowered = text.lower()
    found: set[str] = set()
    for alias, canonical in ALIASES.items():
        if len(alias) <= 3:
            if re.search(rf"(?<![a-z0-9]){re.escape(alias)}(?![a-z0-9])", lowered):
                found.add(canonical)
        elif alias in lowered:
            found.add(canonical)
    return sorted(found)


def extract_domains(text: str) -> list[str]:
    lowered = text.lower()
    return sorted({canon for alias, canon in DOMAIN_ALIASES.items() if alias in lowered})


def seniority_for(years: float, title: str = "") -> str:
    title_l = title.lower()
    if "principal" in title_l or "architect" in title_l or years >= 11:
        return "principal"
    if "manager" in title_l or "head" in title_l:
        return "manager"
    if "lead" in title_l or years >= 8:
        return "lead"
    if "senior" in title_l or years >= 5:
        return "senior"
    return "mid"


def keywords(text: str) -> set[str]:
    tokens = re.findall(r"[a-zA-Z][a-zA-Z0-9+#.\-]{1,}", text.lower())
    return {t for t in tokens if t not in STOPWORDS and len(t) > 2}


def overlap_ratio(needle: Iterable[str], haystack: set[str]) -> float:
    needle = [n for n in needle if n]
    if not needle:
        return 1.0
    return sum(1 for n in needle if n in haystack) / len(needle)


def parse_experience(text: str) -> float | None:
    """Pull total years from explicit statements like '7.5 years' or '7+ years of experience'."""
    patterns = [
        r"(\d{1,2}(?:\.\d)?)\+?\s*(?:years|yrs)\s+(?:of\s+)?(?:total\s+)?experience",
        r"total\s+experience\s*[:\-]?\s*(\d{1,2}(?:\.\d)?)",
        r"(\d{1,2}(?:\.\d)?)\+?\s*(?:years|yrs)",
    ]
    for pattern in patterns:
        match = re.search(pattern, text.lower())
        if match:
            return float(match.group(1))
    return None
