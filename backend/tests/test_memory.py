"""Tests for memory manager (uses an in-memory SQLite via temp path)."""

import tempfile
from pathlib import Path

import pytest

from career_compass.memory.manager import MemoryManager

TEST_USER = "test-owner"


def _tmp_manager():
    tmp = Path(tempfile.mkdtemp())
    return MemoryManager(db_path=str(tmp / "test.db"))


def test_create_and_get_conversation():
    m = _tmp_manager()
    try:
        cid = m.create_conversation(TEST_USER, "Test Chat")
        conv = m.get_conversation(cid, TEST_USER)
        assert conv is not None
        assert conv.id == cid
        assert conv.title == "Test Chat"
    finally:
        m.close()


def test_save_and_get_messages():
    m = _tmp_manager()
    try:
        cid = m.create_conversation(TEST_USER)
        m.save_message(cid, "user", "Hello", TEST_USER)
        m.save_message(cid, "assistant", "Hi there!", TEST_USER)
        msgs = m.get_messages(cid, TEST_USER)
        assert len(msgs) == 2
        assert msgs[0].role == "user"
        assert msgs[0].content == "Hello"
        assert msgs[1].role == "assistant"
    finally:
        m.close()


def test_list_conversations():
    m = _tmp_manager()
    try:
        m.create_conversation(TEST_USER, "First")
        m.create_conversation(TEST_USER, "Second")
        rows = m.list_conversations(TEST_USER, limit=10)
        assert len(rows) == 2
    finally:
        m.close()


def test_preferences_get_set():
    m = _tmp_manager()
    try:
        m.set_preference("theme", "dark")
        assert m.get_preference("theme") == "dark"
        assert m.get_preference("missing") is None
    finally:
        m.close()


def test_delete_conversation():
    m = _tmp_manager()
    try:
        cid = m.create_conversation(TEST_USER, "To delete")
        assert m.delete_conversation(cid, TEST_USER) is True
        assert m.get_conversation(cid, TEST_USER) is None
        assert m.delete_conversation("nonexistent", TEST_USER) is False
    finally:
        m.close()


def test_create_conversation_records_conversation_type():
    m = _tmp_manager()
    try:
        cid = m.create_conversation(TEST_USER, "Plan", conversation_type="roadmap")
        conv = m.get_conversation(cid, TEST_USER)
        assert conv is not None
        assert conv.conversation_type == "roadmap"
        default_cid = m.create_conversation(TEST_USER, "Chat")
        assert m.get_conversation(default_cid, TEST_USER).conversation_type == "conversation"
    finally:
        m.close()


def test_list_conversations_returns_conversation_type():
    m = _tmp_manager()
    try:
        chat_cid = m.create_conversation(TEST_USER, "Chat", conversation_type="conversation")
        roadmap_cid = m.create_conversation(TEST_USER, "Plan", conversation_type="roadmap")
        rows = m.list_conversations(TEST_USER, limit=10)
        types = {r.id: r.conversation_type for r in rows}
        assert types[chat_cid] == "conversation"
        assert types[roadmap_cid] == "roadmap"
    finally:
        m.close()


def test_conversation_queries_and_writes_are_scoped_to_owner():
    m = _tmp_manager()
    try:
        cid = m.create_conversation("owner-a", "Private")
        m.save_message(cid, "user", "Private message", "owner-a")
        assert m.get_conversation(cid, "owner-b") is None
        assert m.get_messages(cid, "owner-b") == []
        assert m.list_conversations("owner-b") == []
        assert m.delete_conversation(cid, "owner-b") is False
        with pytest.raises(ValueError, match="Conversation not found"):
            m.save_message(cid, "assistant", "Unauthorized", "owner-b")
        assert m.get_conversation(cid, "owner-a") is not None
    finally:
        m.close()
