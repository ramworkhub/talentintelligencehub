from __future__ import annotations

from typing import Any


class DomainError(Exception):
    """Base class for typed errors surfaced as RFC 9457 problem+json."""

    status = 400
    code = "domain_error"

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or {}


class NotFound(DomainError):
    status = 404
    code = "not_found"


class Conflict(DomainError):
    status = 409
    code = "conflict"


class Forbidden(DomainError):
    status = 403
    code = "forbidden"


class Unauthorized(DomainError):
    status = 401
    code = "unauthorized"


class ValidationFailed(DomainError):
    status = 422
    code = "validation_failed"


class InvalidTransition(DomainError):
    status = 409
    code = "invalid_transition"


class PolicyDenied(DomainError):
    status = 403
    code = "policy_denied"


class ConfigurationError(DomainError):
    status = 500
    code = "configuration_error"


class BudgetExceeded(DomainError):
    status = 429
    code = "budget_exceeded"


class StepError(Exception):
    """Agent/step failure with an explicit retry class (docs/orchestration.md §8)."""

    RETRYABLE = {"transient"}

    def __init__(self, message: str, *, kind: str = "terminal", details: dict[str, Any] | None = None):
        super().__init__(message)
        self.message = message
        self.kind = kind
        self.details = details or {}

    @property
    def retryable(self) -> bool:
        return self.kind in self.RETRYABLE

    def __str__(self) -> str:
        return f"[{self.kind}] {self.message}"
