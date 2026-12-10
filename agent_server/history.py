"""Conversation-history normalization helpers.

Kept dependency-free (no Databricks SDK / MLflow imports) so it can be unit
tested in isolation. This file is copied verbatim across the OpenAI Agents SDK
templates (agent-openai-agents-sdk, agent-openai-agents-sdk-multiagent,
agent-openai-advanced) — keep the copies in sync.
"""


def normalize_history_items(messages: list[dict]) -> list[dict]:
    """Normalize replayed assistant history items before passing them to Runner.run.

    Newer openai-agents converters only accept a typed assistant history item
    (``{"type": "message", "role": "assistant", ...}``) when it carries an
    ``id``, but clients replay the prior assistant turn without one: the
    built-in chat UI sends an id-less ``content`` list of ``output_text``
    parts, and MLflow evaluation sends plain-string ``content`` (MLflow's
    ``ResponsesAgentRequest`` has no ``id`` field, so any client-supplied id is
    stripped). Those items match no converter branch and raise
    ``UserError: Unhandled item type or structure`` on the second and later
    prompts.

    Collapse both shapes to the easy-input ``{"role", "content"}`` form, which
    every SDK version recognizes without an id. Multiple ``output_text``
    segments are joined with ``"\\n"`` to match the SDK converter's own
    behavior. Items that do carry an ``id`` alongside a content list are left
    untouched so the SDK's native handling (including ``refusal`` parts) still
    applies.
    """
    normalized: list[dict] = []
    for m in messages:
        m_type = m.get("type")
        item_id = m.get("id")
        # The chat UI re-keys replayed items with its own UUIDs. The Responses API rejects
        # item ids that lack the provider prefix ("Expected an ID that begins with 'fc'"),
        # so strip ids from tool-call items (call_id, which links call to output, is kept)
        # and drop reasoning items whose id is not a provider-issued "rs" id.
        if m_type in ("function_call", "function_call_output"):
            if item_id is not None and not str(item_id).startswith("fc"):
                m = {k: v for k, v in m.items() if k != "id"}
            normalized.append(m)
            continue
        if m_type == "reasoning":
            if item_id is None or str(item_id).startswith("rs"):
                normalized.append(m)
            continue
        if m_type != "message" or m.get("role") != "assistant":
            normalized.append(m)
            continue
        content = m.get("content")
        foreign_id = item_id is not None and not str(item_id).startswith("msg")
        if isinstance(content, str):
            normalized.append({"role": "assistant", "content": content})
        elif isinstance(content, list) and ("id" not in m or foreign_id):
            text = "\n".join(
                part.get("text", "")
                for part in content
                if isinstance(part, dict) and part.get("type") == "output_text"
            )
            normalized.append({"role": "assistant", "content": text})
        else:
            normalized.append(m)
    return normalized
