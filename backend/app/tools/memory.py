"""Tools: cross-mission household memory.

Backed by `MemoryRepository` (Firestore), scoped to the current household
via a plain household ID in ADK session state - the repository singleton
itself is imported directly, not carried through session state.
"""

from __future__ import annotations

from google.adk.tools import ToolContext

from ..repositories.memory_repository import get_memory_repository


def recall_memory(query: str, tool_context: ToolContext) -> dict:
    """Recall previously saved facts or preferences about this household
    relevant to `query` (e.g. a past decision, a standing preference, a
    lesson from a completed mission - such as 'buys too many bananas').
    """
    household_id: str = tool_context.state["household_id"]
    facts = get_memory_repository().recall(household_id, query)
    return {"status": "ok", "query": query, "results": [f.content for f in facts]}


def save_memory(fact: str, kind: str, tool_context: ToolContext) -> dict:
    """Persist a fact worth remembering across future missions for this
    household.

    Args:
        fact: The fact to remember, in plain language.
        kind: One of 'preference', 'experience', or 'correction'.
    """
    household_id: str = tool_context.state["household_id"]
    saved = get_memory_repository().save_fact(household_id, kind=kind, content=fact)
    return {"status": "ok", "saved": saved.content}
