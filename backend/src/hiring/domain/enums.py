from __future__ import annotations

from enum import StrEnum


class Role(StrEnum):
    PLATFORM_ADMIN = "platform_admin"
    TA_LEAD = "ta_lead"
    RECRUITER = "recruiter"
    HIRING_MANAGER = "hiring_manager"
    INTERVIEWER = "interviewer"
    AUDITOR = "auditor"


class RequisitionStatus(StrEnum):
    DRAFT = "draft"
    PENDING_APPROVAL = "pending_approval"
    SOURCING = "sourcing"
    SHORTLISTING = "shortlisting"
    APPROVED = "approved"
    OUTREACH = "outreach"
    ON_HOLD = "on_hold"
    CLOSED = "closed"
    CANCELLED = "cancelled"


class ApplicationStage(StrEnum):
    SOURCED = "sourced"
    MATCHED = "matched"
    SCREENED = "screened"
    SHORTLISTED = "shortlisted"
    APPROVED = "approved"
    CONTACTED = "contacted"
    RESPONDED = "responded"
    INTERVIEW = "interview"
    OFFER = "offer"
    HIRED = "hired"
    REJECTED = "rejected"
    DECLINED = "declined"
    WITHDRAWN = "withdrawn"


class CandidateStatus(StrEnum):
    ACTIVE = "active"
    DUPLICATE = "duplicate"
    ARCHIVED = "archived"
    ERASED = "erased"


class SourceChannel(StrEnum):
    INTERNAL = "internal"
    NAUKRI = "naukri"
    LINKEDIN = "linkedin"
    INDEED = "indeed"
    REFERRAL = "referrals"
    CAMPUS = "campus"
    UPLOAD = "upload"


class RunStatus(StrEnum):
    CREATED = "created"
    RUNNING = "running"
    WAITING_APPROVAL = "waiting_approval"
    WAITING_CHILDREN = "waiting_children"
    WAITING_SIGNAL = "waiting_signal"
    PAUSED_BUDGET = "paused_budget"
    FAILED = "failed"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


TERMINAL_RUN_STATUSES = {RunStatus.COMPLETED, RunStatus.FAILED, RunStatus.CANCELLED}
ACTIVE_RUN_STATUSES = {
    RunStatus.CREATED,
    RunStatus.RUNNING,
    RunStatus.WAITING_APPROVAL,
    RunStatus.WAITING_CHILDREN,
    RunStatus.WAITING_SIGNAL,
    RunStatus.PAUSED_BUDGET,
}

ALLOWED_TRANSITIONS: dict[RunStatus, set[RunStatus]] = {
    RunStatus.CREATED: {RunStatus.RUNNING, RunStatus.CANCELLED},
    RunStatus.RUNNING: {
        RunStatus.WAITING_APPROVAL,
        RunStatus.WAITING_CHILDREN,
        RunStatus.WAITING_SIGNAL,
        RunStatus.PAUSED_BUDGET,
        RunStatus.COMPLETED,
        RunStatus.FAILED,
        RunStatus.CANCELLED,
    },
    RunStatus.WAITING_APPROVAL: {RunStatus.RUNNING, RunStatus.FAILED, RunStatus.CANCELLED},
    RunStatus.WAITING_CHILDREN: {RunStatus.RUNNING, RunStatus.FAILED, RunStatus.CANCELLED},
    RunStatus.WAITING_SIGNAL: {RunStatus.RUNNING, RunStatus.FAILED, RunStatus.CANCELLED},
    RunStatus.PAUSED_BUDGET: {RunStatus.RUNNING, RunStatus.CANCELLED},
    RunStatus.FAILED: {RunStatus.RUNNING, RunStatus.CANCELLED},
    RunStatus.COMPLETED: set(),
    RunStatus.CANCELLED: set(),
}


class StepStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    COMMITTED = "committed"
    WAITING = "waiting"
    FAILED = "failed"
    SKIPPED = "skipped"


class ApprovalStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    ESCALATED = "escalated"
    EXPIRED = "expired"


class ApprovalKind(StrEnum):
    JD_APPROVAL = "jd_approval"
    SHORTLIST_APPROVAL = "shortlist_approval"
    OUTREACH_APPROVAL = "outreach_approval"
    INTERVIEW_CONFIRM = "interview_confirm"
    OFFER_APPROVAL = "offer_approval"
    OFFER_RELEASE = "offer_release"


class CommunicationChannel(StrEnum):
    EMAIL = "email"
    WHATSAPP = "whatsapp"
    SMS = "sms"
    PORTAL = "portal"


class CommunicationStatus(StrEnum):
    DRAFT = "draft"
    QUEUED = "queued"
    SENT = "sent"
    DELIVERED = "delivered"
    FAILED = "failed"
    RECEIVED = "received"


class Intent(StrEnum):
    INTERESTED = "interested"
    NOT_INTERESTED = "not_interested"
    NEEDS_INFO = "needs_info"
    NOT_AVAILABLE = "not_available"
    NEGOTIATING = "negotiating"
    NO_RESPONSE = "no_response"
    OPT_OUT = "opt_out"


class InterviewStatus(StrEnum):
    PROPOSED = "proposed"
    SCHEDULED = "scheduled"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    NO_SHOW = "no_show"


class OfferStatus(StrEnum):
    DRAFT = "draft"
    PENDING_APPROVAL = "pending_approval"
    APPROVED = "approved"
    RELEASED = "released"
    ACCEPTED = "accepted"
    DECLINED = "declined"
    WITHDRAWN = "withdrawn"


class AutonomyMode(StrEnum):
    ASSISTED = "assisted"
    CONTROLLED = "controlled"
    AUTONOMOUS = "autonomous"
