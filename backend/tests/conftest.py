"""Use the same safe LangGraph checkpoint deserializer as the application."""

import os

os.environ["LANGGRAPH_STRICT_MSGPACK"] = "true"
