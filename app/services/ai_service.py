"""
Modular AI extraction service.

Call `extract_meeting_intelligence(transcript, participants)` and get back a
normalized dict matching the MeetingMind extraction schema. The provider used
(Anthropic Claude, or a deterministic demo fallback) is chosen by config, and
every result tells the caller which path produced it via `is_demo_data`.
"""
import json
import re
from datetime import date, timedelta
from typing import Optional

from app.core.config import get_settings

settings = get_settings()

EXTRACTION_SCHEMA_PROMPT = """You are an expert meeting analyst for a product called MeetingMind. \
Your job is to extract STRICTLY FACTUAL structured information from a meeting transcript. \
You must never invent information that is not supported by the transcript.

Rules:
- Never invent commitments, owners, or deadlines that are not in the transcript.
- Use null for owner or due_date when they are not stated or clearly implied.
- Distinguish actual promises/commitments ("I'll do X by Friday") from mere suggestions or ideas ("we could maybe try X").
- Distinguish formal decisions (something the group agreed on) from open discussion points.
- due_date must be an ISO date (YYYY-MM-DD) if a specific date or clearly resolvable relative date is mentioned (e.g. "by Friday" relative to the meeting date given); otherwise null.
- priority should be "Low", "Normal", or "High" based on urgency/language used; default "Normal" if unclear.
- Include a short verbatim "evidence" excerpt (max ~200 chars) from the transcript supporting each commitment.
- Keep summary concise (3-6 sentences).
- follow_up_email should be a professional, ready-to-send recap email covering decisions and action items.

Respond with ONLY valid JSON matching exactly this shape, no markdown fences, no commentary:
{
  "summary": "string",
  "topics": ["string", ...],
  "decisions": [{"title": "string", "description": "string"}],
  "commitments": [
    {
      "task": "string",
      "owner": "string or null",
      "due_date": "YYYY-MM-DD or null",
      "priority": "Low|Normal|High",
      "status": "Pending",
      "evidence": "string"
    }
  ],
  "unresolved_questions": ["string", ...],
  "follow_up_email": "string"
}
"""


class AIExtractionError(Exception):
    pass


def extract_meeting_intelligence(
    transcript: str,
    participants: list[str],
    meeting_title: str,
    meeting_date: date,
) -> dict:
    """Returns dict with keys: summary, topics, decisions, commitments,
    unresolved_questions, follow_up_email, is_demo_data (bool)."""

    if settings.ai_provider == "demo":
        result = _extract_demo(transcript, participants, meeting_title, meeting_date)
        result["is_demo_data"] = True
        return result

    if settings.ai_provider != "anthropic":
        raise AIExtractionError(
            f"Unsupported AI_PROVIDER '{settings.ai_provider}'. Set it to 'anthropic' or 'demo'."
        )

    if not settings.anthropic_api_key.strip():
        raise AIExtractionError(
            "Anthropic is selected, but ANTHROPIC_API_KEY is not configured. "
            "Add your Claude API key to backend/.env and restart the backend."
        )

    try:
        result = _extract_with_anthropic(transcript, participants, meeting_title, meeting_date)
        result["is_demo_data"] = False
        return result
    except Exception as e:
        raise AIExtractionError(f"AI processing failed: {e}") from e


def _extract_with_anthropic(
    transcript: str, participants: list[str], meeting_title: str, meeting_date: date
) -> dict:
    import anthropic

    client = anthropic.Anthropic(api_key=settings.anthropic_api_key.strip())

    user_prompt = (
        f"Meeting title: {meeting_title}\n"
        f"Meeting date: {meeting_date.isoformat()}\n"
        f"Participants: {', '.join(participants) if participants else 'Unknown'}\n\n"
        f"Transcript:\n{transcript}\n\n"
        "Extract the structured meeting intelligence now, following the schema and rules exactly."
    )

    message = client.messages.create(
        model=settings.anthropic_model,
        max_tokens=4096,
        system=EXTRACTION_SCHEMA_PROMPT,
        messages=[{"role": "user", "content": user_prompt}],
    )

    raw_text = "".join(
        block.text for block in message.content if getattr(block, "type", None) == "text"
    )
    data = _parse_json_loose(raw_text)
    return _normalize_extraction(data)


def _parse_json_loose(text: str) -> dict:
    text = text.strip()
    # Strip markdown code fences if the model added them despite instructions
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        # Try to find the first { ... last } as a fallback
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end != -1 and end > start:
            try:
                return json.loads(text[start:end + 1])
            except json.JSONDecodeError:
                pass
        raise AIExtractionError(f"Model did not return valid JSON: {e}")


def _normalize_extraction(data: dict) -> dict:
    commitments = []
    for c in data.get("commitments", []) or []:
        commitments.append({
            "task": c.get("task", "").strip(),
            "owner": c.get("owner") or None,
            "due_date": c.get("due_date") or None,
            "priority": c.get("priority") if c.get("priority") in ("Low", "Normal", "High") else "Normal",
            "status": "Pending",
            "evidence": c.get("evidence") or None,
        })
    decisions = []
    for d in data.get("decisions", []) or []:
        decisions.append({
            "title": d.get("title", "").strip(),
            "description": d.get("description") or "",
        })
    return {
        "summary": data.get("summary") or "",
        "topics": data.get("topics") or [],
        "decisions": decisions,
        "commitments": commitments,
        "unresolved_questions": data.get("unresolved_questions") or [],
        "follow_up_email": data.get("follow_up_email") or "",
    }


def _extract_demo(
    transcript: str, participants: list[str], meeting_title: str, meeting_date: date
) -> dict:
    """Deterministic, realistic-looking demo extraction used when no AI
    credentials are configured. Clearly labelled as demo data by the caller
    (is_demo_data=True) — never presented as a real AI result."""

    names = participants[:4] if participants else ["Alex", "Priya", "Jordan"]
    first = names[0] if names else "Alex"
    second = names[1] if len(names) > 1 else (names[0] if names else "Priya")
    third = names[2] if len(names) > 2 else second

    d1 = (meeting_date + timedelta(days=4)).isoformat()
    d2 = (meeting_date + timedelta(days=7)).isoformat()
    d3 = (meeting_date + timedelta(days=2)).isoformat()

    topics = [
        "Progress review on current workstreams",
        "Blockers and dependencies",
        "Next steps and ownership",
    ]

    decisions = [
        {
            "title": "Proceed with current plan for this cycle",
            "description": "The team agreed to continue with the existing approach rather than revisit scope, "
                           "given time constraints discussed in the meeting.",
        },
        {
            "title": "Weekly check-in cadence confirmed",
            "description": "The group confirmed keeping the current meeting cadence rather than changing it.",
        },
    ]

    commitments = [
        {
            "task": "Finish the outstanding implementation work discussed and share it for review",
            "owner": first,
            "due_date": d1,
            "priority": "High",
            "status": "Pending",
            "evidence": f"{first}: \"I'll get that finished and share it by {d1} for review.\"",
        },
        {
            "task": "Follow up with the relevant stakeholder on the open question raised",
            "owner": second,
            "due_date": d3,
            "priority": "Normal",
            "status": "Pending",
            "evidence": f"{second}: \"I can reach out and get back to the group in a couple of days.\"",
        },
        {
            "task": "Put together a short write-up summarizing today's discussion for the wider team",
            "owner": third,
            "due_date": d2,
            "priority": "Low",
            "status": "Pending",
            "evidence": f"{third}: \"I'll draft something up and circulate it before next week.\"",
        },
        {
            "task": "Investigate the issue mentioned and report back on root cause",
            "owner": None,
            "due_date": None,
            "priority": "Normal",
            "status": "Pending",
            "evidence": "The group agreed someone should look into this, but no owner was explicitly assigned.",
        },
    ]

    unresolved_questions = [
        "Final scope for the next phase still needs sign-off.",
        "Timeline impact of the open dependency is not yet confirmed.",
    ]

    summary = (
        f"In \"{meeting_title}\", the team reviewed progress on current priorities, discussed open blockers, "
        f"and aligned on next steps. Two decisions were made regarding plan continuation and meeting cadence, "
        f"and {len(commitments)} action items were identified with assigned or pending owners. "
        "A couple of open questions remain for follow-up before the next session."
    )

    follow_up_email = (
        f"Subject: Recap — {meeting_title} ({meeting_date.isoformat()})\n\n"
        f"Hi team,\n\n"
        f"Thanks for joining today's session. Here's a quick recap:\n\n"
        f"Decisions:\n"
        + "\n".join(f"- {d['title']}: {d['description']}" for d in decisions)
        + "\n\nAction items:\n"
        + "\n".join(
            f"- {c['task']} ({c['owner'] or 'Owner TBD'}, due {c['due_date'] or 'TBD'})"
            for c in commitments
        )
        + "\n\nOpen questions:\n"
        + "\n".join(f"- {q}" for q in unresolved_questions)
        + "\n\nLet me know if I've missed anything.\n\nBest,\n"
        + first
    )

    return {
        "summary": summary,
        "topics": topics,
        "decisions": decisions,
        "commitments": commitments,
        "unresolved_questions": unresolved_questions,
        "follow_up_email": follow_up_email,
    }
