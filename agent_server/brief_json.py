"""JSON contract for the Sales Coach platform (one request in, one JSON object out).

Everything here is pure Python (no Databricks / MLflow imports) so it can be unit tested in
isolation. The LLM only writes statements; this module owns the envelope, the section list,
the citations and all validation, so the platform always receives a well-formed reply.
"""

import json
import re
import uuid
from datetime import datetime, timezone
from typing import Any

SCHEMA_VERSION = "1.0"
AGENT_NAME = "account-brief"

# Exactly these 8 sections, in this order.
SECTIONS: list[tuple[str, str]] = [
    ("why_now", "Why Now"),
    ("leadership_ownership", "Leadership & Ownership"),
    ("relationship_history", "Relationship History"),
    ("growth_initiatives", "Growth Initiatives"),
    ("credit_collateral_tenor", "Credit, Collateral & Tenor"),
    ("generation_position", "Generation Position"),
    ("engagement_signals", "Engagement Signals"),
    ("risks_questions", "Risks & Questions"),
]
CREDIT_KEY = "credit_collateral_tenor"
STATEMENT_SECTION_KEYS = [k for k, _ in SECTIONS if k != CREDIT_KEY]

# fieldsToConfirm: allowed fields and the default question used when the model gives none.
FIELDS_TO_CONFIRM: dict[str, str] = {
    "contracting_entity": "Which legal entity would sign, and is it the account named here?",
    "credit_support": "What credit support is realistic for this customer?",
    "collateral": "What is the customer's collateral preference?",
    "tenor": "What contract term is the customer comfortable with?",
    "guarantee": "Is a parent or affiliate guarantee available or required?",
}

# Optional top-level blocks (names fixed by the platform contract).
OVERVIEW_FIELDS = ("summary", "typical_term", "commodity", "target_customers", "key_value")
MAX_LIST = 10

LABELS = ("fact", "hypothesis")
DECLINE_REASONS = (
    "no_evidence",
    "permission_denied",
    "out_of_scope",
    "pricing_request",
    "insufficient_input",
)
DEFAULT_DECLINE_MESSAGES = {
    "no_evidence": "No usable evidence was found for this account.",
    "permission_denied": "You do not have access to the evidence needed for this brief.",
    "out_of_scope": "This request is outside the scope of the account brief.",
    "pricing_request": "Pricing is outside this brief. Please contact Retail Pricing.",
    "insufficient_input": "The request did not identify a single account. Provide account.salesforceId.",
}

# Never let pricing reach the UI, whatever the model wrote.
_PRICING = re.compile(r"[$€£]\s?\d|\d\s?(?:USD|EUR)\b|/\s?MWh\b|\bper\s+MWh\b", re.I)
_SF_ID = re.compile(r"^[A-Za-z0-9]{15,18}$")
_SUFFIX_WORDS = {
    "inc", "incorporated", "corp", "corporation", "co", "company", "llc", "lp", "llp",
    "ltd", "limited", "plc", "the",
}


# --------------------------------------------------------------------------- request


def extract_user_text(items: list[dict]) -> str:
    """Text of the last user message in a Responses-API ``input`` list."""
    for item in reversed(items):
        if item.get("role") != "user":
            continue
        content = item.get("content")
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            return "".join(
                p.get("text", "") for p in content if isinstance(p, dict) and isinstance(p.get("text"), str)
            )
    return ""


def _clean(value: Any, limit: int = 200) -> str | None:
    if not isinstance(value, str):
        return None
    value = value.strip()
    return value[:limit] if value else None


def parse_request(text: str) -> dict[str, Any]:
    """Parse the platform's JSON message. A plain-text message is treated as a company name
    (the local test page and the chat UI send plain text); the agent never asks a follow-up."""
    text = (text or "").strip()
    payload: Any = None
    try:
        payload = json.loads(text)
    except ValueError:
        pass
    if not isinstance(payload, dict):
        payload = {"account": {"name": text}} if text else {}
    account = payload.get("account") if isinstance(payload.get("account"), dict) else {}
    sf_id = _clean(account.get("salesforceId")) or _clean(account.get("accountId"))
    if sf_id and not _SF_ID.match(sf_id):
        sf_id = None
    return {
        "correlationId": _clean(payload.get("correlationId"), 128) or str(uuid.uuid4()),
        "audience": payload.get("audience"),
        "user": payload.get("user") if isinstance(payload.get("user"), dict) else None,
        "salesforceId": sf_id,
        "name": _clean(account.get("name")),
        "opportunity": payload.get("opportunity") if isinstance(payload.get("opportunity"), dict) else None,
    }


def normalize_name(name: str) -> str:
    """Compare company names ignoring case, punctuation and legal suffixes ("Corp" vs "Corp.")."""
    tokens = re.findall(r"[a-z0-9]+", (name or "").lower())
    kept = [t for t in tokens if t not in _SUFFIX_WORDS]
    return " ".join(kept or tokens)


def pick_account(matches: list[dict], name: str, more_exist: bool) -> tuple[dict | None, str | None]:
    """Choose one account from a name search, or return (None, decline_reason)."""
    if not matches:
        return None, "no_evidence"
    wanted = normalize_name(name)
    exact = [m for m in matches if normalize_name(m.get("Name", "")) == wanted]
    if len(exact) == 1:
        return exact[0], None
    if len(matches) == 1 and not more_exist:
        return matches[0], None
    return None, "insufficient_input"


# --------------------------------------------------------------------------- citations


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def build_citations(
    record: dict[str, Any], guide: dict[str, Any] | None, request: dict[str, Any], today: str
) -> dict[str, dict[str, Any]]:
    """Every source the model may cite. The Salesforce citation id is the Salesforce record ID."""
    audience = request.get("audience")
    sf_id = record["Id"]
    updated = (record.get("LastModifiedDate") or "")[:10] or today
    excerpt_fields = ["Name", "Type", "Industry", "BillingCity", "BillingState", "BillingCountry"]
    excerpt = "; ".join(f"{f}: {record[f]}" for f in excerpt_fields if record.get(f))[:400]
    citations: dict[str, dict[str, Any]] = {
        sf_id: {
            "id": sf_id,
            "title": f"Salesforce Account - {record.get('Name', '')}",
            "source": "Salesforce Account",
            "updated": updated,
            "scope": "account",
            "confidence": "verified",
            "excerpt": excerpt,
            "documentId": sf_id,
            "accessDecision": {"decision": "allowed", "reason": "Account record visible to the requesting audience."},
            "freshness": {"status": "current", "detail": f"As of {updated}; no freshness threshold configured."},
            "claimUse": "evidence",
            "audience": audience,
        }
    }
    if guide:
        g_updated = guide.get("updated") or today
        citations["training-guide"] = {
            "id": "training-guide",
            "title": guide.get("document") or "Nuclear PPA Sales Coach Training Guide",
            "source": "Sales Coach Training Guide",
            "updated": g_updated,
            "scope": "global",
            "confidence": "verified",
            "excerpt": "Qualification rules, discovery questions, objections and conversation sequence.",
            "documentId": "nuclear-ppa-sales-coach-training-guide",
            "accessDecision": {"decision": "allowed", "reason": "Shared coaching content."},
            "freshness": {"status": "current", "detail": f"As of {g_updated}; no freshness threshold configured."},
            "claimUse": "guidance",
            "audience": audience,
        }
    if request.get("opportunity"):
        citations["request-opportunity"] = {
            "id": "request-opportunity",
            "title": "Opportunity details supplied in the request",
            "source": "Sales Coach request",
            "updated": today,
            "scope": "opportunity",
            "confidence": "needs_review",
            "excerpt": json.dumps(request["opportunity"], ensure_ascii=False)[:400],
            "documentId": "request-opportunity",
            "accessDecision": {"decision": "allowed", "reason": "Supplied by the requesting user."},
            "freshness": {"status": "unknown", "detail": "Seller-supplied; not verified against a governed record."},
            "claimUse": "context",
            "audience": audience,
        }
    return citations


# --------------------------------------------------------------------------- model output


def parse_model_output(text: str) -> dict[str, Any]:
    """Extract the JSON object from the model reply. Raises ValueError when there is none."""
    text = (text or "").strip()
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("reply contained no JSON object")
    try:
        data = json.loads(text[start : end + 1])
    except ValueError as exc:
        raise ValueError(f"reply was not valid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError("reply JSON must be an object")
    return data


def _statement(raw: Any, allowed: set[str]) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    text = raw.get("text")
    label = raw.get("label")
    ids = raw.get("citationIds")
    if not isinstance(text, str) or not text.strip() or label not in LABELS:
        return None
    if _PRICING.search(text) or not isinstance(ids, list):
        return None
    ids = [i for i in dict.fromkeys(ids) if isinstance(i, str) and i in allowed]
    if not ids:
        return None
    return {"text": text.strip(), "label": label, "citationIds": ids}


def _statements(raw: Any, allowed: set[str]) -> list[dict[str, Any]]:
    if not isinstance(raw, list):
        return []
    return [s for s in (_statement(r, allowed) for r in raw) if s]


def _rows(raw: Any, fields: tuple[str, ...], allowed: set[str]) -> list[dict[str, Any]]:
    """Rows of {"field", "statements"}: known fields only, one row per field, at most len(fields)."""
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict) or item.get("field") not in fields or item["field"] in seen:
            continue
        stmts = _statements(item.get("statements"), allowed)
        if stmts:
            seen.add(item["field"])
            rows.append({"field": item["field"], "statements": stmts})
    return rows[: len(fields)]


def declined(request: dict[str, Any], reason: str, message: str | None = None, account: dict | None = None,
             *, model: str, version: str) -> dict[str, Any]:
    out: dict[str, Any] = {
        "schemaVersion": SCHEMA_VERSION,
        "correlationId": request["correlationId"],
        "agent": {"name": AGENT_NAME, "version": version, "model": model},
        "generatedAt": _now(),
        "status": "declined",
        "declined": {"reason": reason, "message": message or DEFAULT_DECLINE_MESSAGES[reason]},
        "citations": [],
    }
    if account:
        out["account"] = account
    return out


def assemble(
    model_out: dict[str, Any],
    *,
    request: dict[str, Any],
    record: dict[str, Any],
    citations: dict[str, dict[str, Any]],
    model: str,
    version: str,
) -> dict[str, Any]:
    """Build the final reply from the model's statements. Unsupported statements are dropped."""
    account = {"accountId": record["Id"], "name": record.get("Name", ""), "salesforceId": record["Id"]}
    meta = {"model": model, "version": version}

    decline = model_out.get("decline")
    if isinstance(decline, dict) and decline.get("reason") in DECLINE_REASONS:
        msg = decline.get("message") if isinstance(decline.get("message"), str) else None
        return declined(request, decline["reason"], msg, account, **meta)

    allowed = set(citations)
    raw_sections = model_out.get("sections") if isinstance(model_out.get("sections"), dict) else {}
    sections: list[dict[str, Any]] = []
    for key, title in SECTIONS:
        if key == CREDIT_KEY:
            continue
        stmts = _statements(raw_sections.get(key), allowed)
        sections.append(
            {"key": key, "title": title, "status": "ok" if stmts else "no_evidence", "statements": stmts}
        )

    # credit_collateral_tenor: no statements, only fieldsToConfirm (all five always present).
    model_fields: dict[str, dict[str, Any]] = {}
    for item in model_out.get("creditCollateralTenor") or []:
        if isinstance(item, dict) and item.get("field") in FIELDS_TO_CONFIRM and item["field"] not in model_fields:
            model_fields[item["field"]] = item
    fields_to_confirm = []
    for field, default_q in FIELDS_TO_CONFIRM.items():
        item = model_fields.get(field, {})
        question = item.get("question") if isinstance(item.get("question"), str) and item["question"].strip() else default_q
        fields_to_confirm.append(
            {"field": field, "question": question.strip(), "knownFacts": _statements(item.get("knownFacts"), allowed)}
        )
    credit = {"key": CREDIT_KEY, "title": dict(SECTIONS)[CREDIT_KEY], "status": "ok",
              "statements": [], "fieldsToConfirm": fields_to_confirm}
    order = [k for k, _ in SECTIONS]
    by_key = {s["key"]: s for s in sections} | {CREDIT_KEY: credit}
    sections = [by_key[k] for k in order]

    meeting = _statements(model_out.get("meetingPreparation"), allowed)

    talking_points = _statements(model_out.get("talkingPoints"), allowed)[:MAX_LIST]
    next_steps = _statements(model_out.get("nextSteps"), allowed)[:MAX_LIST]
    overview = _rows(model_out.get("nuclearPpaOverview"), OVERVIEW_FIELDS, allowed)

    # Nothing usable at all (not even a cited hypothesis): decline instead of an empty brief.
    has_content = meeting or talking_points or next_steps or overview or any(s["statements"] for s in sections) or any(f["knownFacts"] for f in fields_to_confirm)
    if not has_content:
        return declined(request, "no_evidence", None, account, **meta)

    gaps = []
    for g in model_out.get("knownGaps") or []:
        text = g.get("text") if isinstance(g, dict) else g
        if isinstance(text, str) and text.strip() and not _PRICING.search(text):
            gaps.append({"gapId": f"gap-{len(gaps) + 1}", "text": text.strip()})

    used: set[str] = set()
    for st in talking_points + next_steps:
        used.update(st["citationIds"])
    for row in overview:
        for st in row["statements"]:
            used.update(st["citationIds"])
    for s in sections:
        for st in s["statements"]:
            used.update(st["citationIds"])
    for st in meeting:
        used.update(st["citationIds"])
    for f in fields_to_confirm:
        for st in f["knownFacts"]:
            used.update(st["citationIds"])

    out: dict[str, Any] = {
        "schemaVersion": SCHEMA_VERSION,
        "correlationId": request["correlationId"],
        "agent": {"name": AGENT_NAME, "version": version, "model": model},
        "generatedAt": _now(),
        "status": "ok",
        "account": account,
        "sections": sections,
        "meetingPreparation": {"statements": meeting},
        "knownGaps": gaps,
        "citations": [c for cid, c in citations.items() if cid in used],
    }
    # Optional blocks are omitted when empty so the page shows "No evidence found".
    if talking_points:
        out["talkingPoints"] = talking_points
    if next_steps:
        out["nextSteps"] = next_steps
    if overview:
        out["nuclearPpaOverview"] = overview
    return out
