"""Tests for the recall_memory/save_memory tools and the shopping-history
demo flow the product spec requires: a reported waste/consumption lesson
during one mission can be recalled and used to influence a quantity on a
later mission (see the memory paragraph in app.agent's INSTRUCTION)."""

from __future__ import annotations

from app.tools.memory import recall_memory, save_memory
from tests.fakes import InMemoryMemoryRepository


class _FakeToolContext:
    """Duck-typed stand-in for google.adk.tools.ToolContext - these tools
    only ever touch `.state["household_id"]`."""

    def __init__(self, state: dict):
        self.state = state


def _patch_memory_repo(monkeypatch, memories: InMemoryMemoryRepository):
    import app.tools.memory as module

    monkeypatch.setattr(module, "get_memory_repository", lambda: memories)


def test_save_memory_persists_a_fact_with_its_kind(monkeypatch):
    memories = InMemoryMemoryRepository()
    _patch_memory_repo(monkeypatch, memories)
    tool_context = _FakeToolContext({"household_id": "household-1"})

    result = save_memory(
        fact="We bought too many bananas and three were wasted.",
        kind="experience",
        tool_context=tool_context,
    )

    assert result["status"] == "ok"
    saved = memories.recall("household-1", "")
    assert len(saved) == 1
    assert saved[0].kind == "experience"
    assert saved[0].content == "We bought too many bananas and three were wasted."


def test_recall_memory_finds_a_previously_saved_lesson_by_substring(monkeypatch):
    memories = InMemoryMemoryRepository()
    _patch_memory_repo(monkeypatch, memories)
    tool_context = _FakeToolContext({"household_id": "household-1"})

    save_memory(
        fact="We bought too many bananas and three were wasted.",
        kind="experience",
        tool_context=tool_context,
    )
    save_memory(
        fact="Nobody at home likes mushrooms.", kind="preference", tool_context=tool_context
    )

    result = recall_memory(query="bananas", tool_context=tool_context)

    assert result["status"] == "ok"
    assert result["results"] == ["We bought too many bananas and three were wasted."]


def test_recall_memory_is_scoped_per_household(monkeypatch):
    memories = InMemoryMemoryRepository()
    _patch_memory_repo(monkeypatch, memories)

    save_memory(
        fact="We bought too many bananas and three were wasted.",
        kind="experience",
        tool_context=_FakeToolContext({"household_id": "household-1"}),
    )

    result = recall_memory(
        query="bananas", tool_context=_FakeToolContext({"household_id": "household-2"})
    )

    assert result["results"] == []


def test_shopping_history_demo_flow_lesson_is_recallable_for_a_future_mission(monkeypatch):
    """The exact product-spec demo: after shopping, the household reports
    banana waste; a later mission's recall_memory call for that item
    surfaces the lesson so the agent can adjust the quantity it proposes."""
    memories = InMemoryMemoryRepository()
    _patch_memory_repo(monkeypatch, memories)
    household_state = {"household_id": "household-1"}

    # After a completed shopping mission, the household reports the outcome.
    save_memory(
        fact="We bought too many bananas and three were wasted.",
        kind="experience",
        tool_context=_FakeToolContext(household_state),
    )

    # A later mission reasoning cycle checks memory before setting a quantity.
    recalled = recall_memory(query="bananas", tool_context=_FakeToolContext(household_state))

    assert recalled["results"] == ["We bought too many bananas and three were wasted."]
