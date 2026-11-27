from __future__ import annotations

from typing import Any

from hiring.domain.models import (
    Application,
    Approval,
    Candidate,
    Communication,
    Interview,
    Offer,
    Requisition,
    WorkflowEvent,
    WorkflowRun,
    WorkflowStep,
)


def _iso(value: Any) -> str | None:
    return value.isoformat() if value is not None else None


def requisition_out(req: Requisition) -> dict[str, Any]:
    return {
        "id": req.id,
        "title": req.title,
        "client": req.client,
        "description": req.description,
        "location": req.location,
        "work_mode": req.work_mode,
        "employment_type": req.employment_type,
        "min_experience": req.min_experience,
        "max_experience": req.max_experience,
        "positions": req.positions,
        "notice_preference": req.notice_preference,
        "salary_min": req.salary_min,
        "salary_max": req.salary_max,
        "priority": req.priority,
        "status": req.status,
        "skills": req.skills or [],
        "parsed": req.parsed or {},
        "jd": req.jd or {},
        "criteria": req.criteria or {},
        "hiring_manager_id": req.hiring_manager_id,
        "recruiter_id": req.recruiter_id,
        "run_id": req.run_id,
        "created_at": _iso(req.created_at),
        "updated_at": _iso(req.updated_at),
        "launched_at": _iso(req.launched_at),
    }


def candidate_out(candidate: Candidate, *, reveal: bool = False) -> dict[str, Any]:
    from hiring.core.security import FieldCipher
    from hiring.core.config import get_settings

    cipher = FieldCipher(get_settings().security.field_key)
    email = cipher.decrypt(candidate.email_enc)
    phone = cipher.decrypt(candidate.phone_enc)
    masked = None
    if email and not reveal:
        local, _, domain = email.partition("@")
        masked = f"{local[:2]}***@{domain}"
    return {
        "id": candidate.id,
        "full_name": candidate.full_name,
        "email": email if reveal else masked,
        "phone": phone if reveal else (f"***{phone[-4:]}" if phone else None),
        "location": candidate.location,
        "current_title": candidate.current_title,
        "current_employer": candidate.current_employer,
        "total_experience": candidate.total_experience,
        "relevant_experience": candidate.relevant_experience,
        "notice_days": candidate.notice_days,
        "current_ctc": candidate.current_ctc,
        "expected_ctc": candidate.expected_ctc,
        "skills": candidate.skills or [],
        "domains": candidate.domains or [],
        "education": candidate.education or [],
        "status": candidate.status,
        "consent": candidate.consent or {},
    }


def application_out(
    application: Application, candidate: Candidate | None = None, *, reveal: bool = False
) -> dict[str, Any]:
    data = {
        "id": application.id,
        "requisition_id": application.requisition_id,
        "candidate_id": application.candidate_id,
        "stage": application.stage,
        "status": application.status,
        "match_score": application.match_score,
        "match": application.match or {},
        "parse": application.parse or {},
        "screening": application.screening or {},
        "outcome": application.outcome or {},
        "shortlisted": application.shortlisted,
        "rejection_reason": application.rejection_reason,
        "owner_id": application.owner_id,
        "run_id": application.run_id,
        "stage_changed_at": _iso(application.stage_changed_at),
        "created_at": _iso(application.created_at),
    }
    if candidate is not None:
        data["candidate"] = candidate_out(candidate, reveal=reveal)
    return data


def approval_out(approval: Approval) -> dict[str, Any]:
    return {
        "id": approval.id,
        "run_id": approval.run_id,
        "kind": approval.kind,
        "title": approval.title,
        "required_role": approval.required_role,
        "status": approval.status,
        "payload": approval.payload or {},
        "entity_type": approval.entity_type,
        "entity_id": approval.entity_id,
        "due_at": _iso(approval.due_at),
        "decided_by": approval.decided_by,
        "decided_at": _iso(approval.decided_at),
        "decision_note": approval.decision_note,
        "decision": approval.decision or {},
        "created_at": _iso(approval.created_at),
    }


def run_out(run: WorkflowRun, *, include_context: bool = False) -> dict[str, Any]:
    data = {
        "id": run.id,
        "definition_key": run.definition_key,
        "definition_version": run.definition_version,
        "subject_type": run.subject_type,
        "subject_id": run.subject_id,
        "parent_run_id": run.parent_run_id,
        "status": run.status,
        "current_node": run.current_node,
        "waiting_for": run.waiting_for,
        "attempts": run.attempts,
        "usage": run.usage or {},
        "budget": run.budget or {},
        "error": run.error,
        "awaiting_approval_id": run.awaiting_approval_id,
        "next_run_at": _iso(run.next_run_at),
        "started_at": _iso(run.started_at),
        "finished_at": _iso(run.finished_at),
        "created_at": _iso(run.created_at),
    }
    if include_context:
        data["context"] = run.context or {}
    return data


def step_out(step: WorkflowStep) -> dict[str, Any]:
    return {
        "id": step.id,
        "run_id": step.run_id,
        "seq": step.seq,
        "node": step.node,
        "node_type": step.node_type,
        "agent": step.agent,
        "attempt": step.attempt,
        "status": step.status,
        "output": step.output or {},
        "error": step.error,
        "tokens": step.tokens,
        "cost_usd": step.cost_usd,
        "started_at": _iso(step.started_at),
        "finished_at": _iso(step.finished_at),
        "duration_ms": step.duration_ms,
    }


def event_out(event: WorkflowEvent) -> dict[str, Any]:
    return {
        "id": event.id,
        "seq": event.seq,
        "type": event.type,
        "node": event.node,
        "payload": event.payload or {},
        "actor": event.actor,
        "created_at": _iso(event.created_at),
    }


def communication_out(item: Communication) -> dict[str, Any]:
    return {
        "id": item.id,
        "application_id": item.application_id,
        "channel": item.channel,
        "direction": item.direction,
        "subject": item.subject,
        "body": item.body,
        "status": item.status,
        "intent": item.intent,
        "sent_at": _iso(item.sent_at),
        "created_at": _iso(item.created_at),
    }


def interview_out(item: Interview) -> dict[str, Any]:
    return {
        "id": item.id,
        "application_id": item.application_id,
        "round_no": item.round_no,
        "mode": item.mode,
        "starts_at": _iso(item.starts_at),
        "ends_at": _iso(item.ends_at),
        "interviewer_ids": item.interviewer_ids or [],
        "meeting_link": item.meeting_link,
        "status": item.status,
        "feedback": item.feedback or {},
        "scorecard": item.scorecard or {},
    }


def offer_out(item: Offer) -> dict[str, Any]:
    return {
        "id": item.id,
        "application_id": item.application_id,
        "ctc": item.ctc,
        "breakup": item.breakup or {},
        "status": item.status,
        "released_at": _iso(item.released_at),
        "decided_at": _iso(item.decided_at),
        "decline_reason": item.decline_reason,
    }
