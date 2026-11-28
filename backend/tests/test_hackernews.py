"""Hacker News public hiring thread: parsing, filtering, provenance."""

from __future__ import annotations

import httpx

from hiring.integrations.ports import SearchQuery
from hiring.integrations.providers.hackernews import HackerNewsSourceAdapter, map_comment, Story

STORY_ID = "50338726"


def _story() -> Story:
    return Story(
        id=STORY_ID,
        title="Ask HN: Who wants to be hired? (November 2026)",
        created_at="2026-11-02T16:01:37Z",
        url=f"https://news.ycombinator.com/item?id={STORY_ID}",
    )


def _comment(object_id: str, text: str, *, parent: str = STORY_ID, author: str = "someone") -> dict:
    return {
        "objectID": object_id,
        "parent_id": parent,
        "author": author,
        "comment_text": text,
        "created_at": "2026-11-03T10:00:00Z",
    }


JAVA = """<p>Location: Hyderabad, India<br>Remote: Yes<br>Willing to relocate: No</p>
<p>Technologies: Java, Spring Boot, AWS, Kafka, PostgreSQL</p>
<p>Résumé/CV: <a href="https://example.com/cv">https://example.com/cv</a><br>Email: ishaan.hn@gmail.com</p>
<p>7 years building payments backends.</p>"""

NOEMAIL = """<p>Location: Berlin, Germany<br>Remote: Yes</p>
<p>Technologies: Python, Django, AWS</p>
<p>Résumé/CV: https://example.com/cv</p>"""


def test_maps_template_fields() -> None:
    profile = map_comment(_comment("1", JAVA, author="ishaan"), _story())
    assert profile is not None
    assert profile.external_id == "hn_1"
    assert profile.email == "ishaan.hn@gmail.com"
    assert profile.location.startswith("Hyderabad")
    assert "Java" in profile.skills and "Spring Boot" in profile.skills
    assert profile.total_experience == 7
    assert profile.consent["basis"] == "public_post"
    assert profile.meta["thread_id"] == STORY_ID
    assert "payments" in profile.resume_text


def test_skips_posts_without_email_or_template() -> None:
    assert map_comment(_comment("2", NOEMAIL), _story()) is None
    noise = _comment("3", "All I've got from this post is scam emails, anyone more fortunate?")
    assert map_comment(noise, _story()) is None


def test_search_filters_replies_skills_and_limit() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/search_by_date"):
            return httpx.Response(
                200,
                json={
                    "hits": [
                        {
                            "objectID": STORY_ID,
                            "title": "Ask HN: Who wants to be hired? (November 2026)",
                            "created_at_i": 1762099297,
                            "created_at": "2026-11-02T16:01:37Z",
                        }
                    ]
                },
            )
        if int(request.url.params.get("page", 0)) > 0:
            return httpx.Response(200, json={"hits": []})
        return httpx.Response(
            200,
            json={
                "hits": [
                    _comment("1", JAVA, author="ishaan"),
                    _comment("2", NOEMAIL),
                    _comment("3", "scam emails", author="noise"),
                    _comment("4", JAVA, parent="999", author="reply-guy"),
                    {
                        "objectID": "5",
                        "parent_id": STORY_ID,
                        "author": "pythonista",
                        "comment_text": (
                            "<p>Location: Pune, India<br>Technologies: Python, Django, AWS</p>"
                            "<p>Email: py@gmail.com</p>"
                        ),
                    },
                ]
            },
        )

    adapter = HackerNewsSourceAdapter(transport=httpx.MockTransport(handler))
    result = adapter.search(
        SearchQuery(requisition_id="req_test", must_skills=["Java"], limit=10)
    )
    assert [profile.external_id for profile in result.profiles] == ["hn_1"]
    assert result.meta["thread_id"] == STORY_ID
    assert result.meta["live"] is True
    assert result.meta["scanned"] == 4  # top-level only; the reply is excluded
    assert result.cost_usd == 0.0


def test_health_reports_thread() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "hits": [
                    {
                        "objectID": STORY_ID,
                        "title": "Ask HN: Who wants to be hired? (November 2026)",
                        "created_at_i": 1762099297,
                    }
                ]
            },
        )

    adapter = HackerNewsSourceAdapter(transport=httpx.MockTransport(handler))
    health = adapter.health()
    assert health["ok"] is True
    assert health["detail"]["thread"].startswith("Ask HN: Who wants to be hired")
