from __future__ import annotations

import json
import os
import re
from typing import Any

import httpx

from hiring.core.config import LLMSettings
from hiring.core.errors import ConfigurationError, StepError
from hiring.integrations.ports import LLMUsage


class FakeLLM:
    """Deterministic, offline provider. Same inputs -> same outputs, zero cost.

    Used in dev/test and as the graceful-degradation path in prod when the LLM is unavailable.
    """

    MODEL = "fake-deterministic"

    def complete_json(
        self, *, task: str, system: str, user: str, schema: dict[str, Any] | None = None
    ) -> tuple[dict[str, Any], LLMUsage]:
        handler = getattr(self, f"_{task.replace('.', '_')}", None)
        payload: dict[str, Any] = handler(user, system) if handler else {"text": user.strip()[:400]}
        return payload, LLMUsage(tokens=max(1, len(user) // 4), cost_usd=0.0, model=self.MODEL)

    def complete_text(self, *, task: str, system: str, user: str, max_tokens: int = 800) -> tuple[str, LLMUsage]:
        payload, usage = self.complete_json(task=task, system=system, user=user)
        text = payload.get("text") or payload.get("summary") or json.dumps(payload)
        return str(text)[: max_tokens * 4], usage

    # -- task handlers ----------------------------------------------------------
    def _jd_generate(self, user: str, system: str) -> dict[str, Any]:
        title = _find(user, r"title[\"']?\s*[:=]\s*[\"']?([^\"'\n,}]+)") or "the role"
        return {
            "summary": f"We are hiring a {title.strip()} to own delivery across a modern, "
            "cloud-native stack. You will work with product and platform teams on systems that "
            "serve regulated enterprise customers.",
            "responsibilities": [
                "Design, build and operate services across the hiring stack",
                "Partner with product, QA and platform teams on delivery",
                "Improve reliability, observability and engineering standards",
            ],
            "must_have": [],
            "nice_to_have": [],
        }

    def _classify_response(self, user: str, system: str) -> dict[str, Any]:
        text = user.lower()
        if any(w in text for w in ("not interested", "no thanks", "not looking")):
            intent, confidence = "not_interested", 0.9
        elif any(w in text for w in ("unsubscribe", "stop contacting", "remove me")):
            intent, confidence = "opt_out", 0.98
        elif any(w in text for w in ("interested", "share the jd", "tell me more", "yes")):
            intent, confidence = "interested", 0.88
        elif any(w in text for w in ("next week", "busy", "later", "not available")):
            intent, confidence = "not_available", 0.7
        elif any(w in text for w in ("lpa", "salary", "compensation", "ctc")):
            intent, confidence = "negotiating", 0.75
        else:
            intent, confidence = "needs_info", 0.55
        notice = _find(text, r"(\d{2,3})\s*day")
        ctc = _find(text, r"(\d{1,2}(?:\.\d)?)\s*(?:lpa|lakh)")
        return {
            "intent": intent,
            "confidence": confidence,
            "notice_days": int(notice) if notice else None,
            "expected_ctc_lpa": float(ctc) if ctc else None,
            "summary": "Candidate replied; intent inferred from message content.",
        }

    def _draft_outreach(self, user: str, system: str) -> dict[str, Any]:
        return {"text": "Hi, I came across your profile and would like to discuss an opportunity."}

    def _summarize_feedback(self, user: str, system: str) -> dict[str, Any]:
        return {
            "summary": "Panel feedback recorded. Two evaluators strong on technical depth; one "
            "flagged communication clarity for a client-facing track.",
            "consensus": "proceed",
        }

    def _draft_offer(self, user: str, system: str) -> dict[str, Any]:
        return {
            "letter": "Dear Candidate,\n\nWe are pleased to extend an offer of employment.\n\n"
            "This offer is subject to standard background verification and document checks.\n"
        }


def _find(text: str, pattern: str) -> str | None:
    match = re.search(pattern, text, re.IGNORECASE)
    return match.group(1) if match else None


class OpenAIProvider:
    """Real provider, enabled only when llm.mode=openai and a key exists."""

    def __init__(self, settings: LLMSettings, api_key: str) -> None:
        self._settings = settings
        self._api_key = api_key
        self._url = "https://api.openai.com/v1/chat/completions"

    def _call(self, system: str, user: str, *, json_mode: bool) -> tuple[str, LLMUsage]:
        body: dict[str, Any] = {
            "model": self._settings.model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "temperature": self._settings.temperature,
            "max_tokens": self._settings.max_tokens,
        }
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        try:
            with httpx.Client(timeout=45) as client:
                resp = client.post(
                    self._url,
                    headers={"Authorization": f"Bearer {self._api_key}"},
                    json=body,
                )
            resp.raise_for_status()
            data = resp.json()
        except httpx.HTTPError as exc:
            raise StepError(f"llm request failed: {exc}", kind="transient") from exc
        usage = data.get("usage", {})
        tokens = int(usage.get("total_tokens", 0))
        return (
            data["choices"][0]["message"]["content"],
            LLMUsage(tokens=tokens, cost_usd=tokens / 1_000_000 * 0.4, model=self._settings.model),
        )

    def complete_json(
        self, *, task: str, system: str, user: str, schema: dict[str, Any] | None = None
    ) -> tuple[dict[str, Any], LLMUsage]:
        text, usage = self._call(system, user, json_mode=True)
        try:
            return json.loads(text), usage
        except json.JSONDecodeError as exc:
            raise StepError(f"llm returned non-JSON for task {task}", kind="validation") from exc

    def complete_text(self, *, task: str, system: str, user: str, max_tokens: int = 800) -> tuple[str, LLMUsage]:
        return self._call(system, user, json_mode=False)


def build_llm(settings: LLMSettings):
    if settings.mode == "openai":
        key = os.environ.get("OPENAI_API_KEY")
        if not key:
            raise ConfigurationError("llm.mode=openai requires OPENAI_API_KEY")
        return OpenAIProvider(settings, key)
    return FakeLLM()
