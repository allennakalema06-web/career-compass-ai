"""Retrieval-augmented generation tool for career knowledge.

The agent calls this tool to fetch relevant passages from the career knowledge
base before drafting an answer. Retrieval is a decision point inside the agent
loop, making the RAG behaviour agentic.
"""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from career_compass.config import settings
from career_compass.rag.retriever import retriever
from career_compass.tools.base import CareerTool, ToolResult


class RAGInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    query: str = Field(..., min_length=1, max_length=512, description="Search query for career knowledge")
    sector: str | None = Field(None, max_length=128, description="Optional occupational sector to focus the search")
    country: str | None = Field(
        None, max_length=64, description="Optional country or geographic coverage to scope results"
    )
    occupation_code: str | None = Field(
        None, max_length=16, description="Optional ISCO occupation code to scope results"
    )
    use_hybrid: bool = Field(
        True, description="Whether to combine semantic and keyword retrieval (hybrid)"
    )


class RAGCitation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int = Field(ge=1)
    source: str = Field(min_length=1)
    snippet: str | None = None
    section: str | None = None
    heading_path: str | None = None
    source_organization: str | None = None
    source_url: str | None = None
    country_coverage: str | None = None
    occupational_sector: str | None = None
    isco_major_group: str | None = None
    occupation_code: str | None = None
    publication_date: str | None = None
    last_updated: str | None = None
    licence: str | None = None
    authoritative: bool | None = None

    @field_validator("source")
    @classmethod
    def source_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("RAG citation source cannot be blank.")
        return value.strip()

    @field_validator(
        "snippet",
        "section",
        "heading_path",
        "source_organization",
        "source_url",
        "country_coverage",
        "occupational_sector",
        "isco_major_group",
        "occupation_code",
        "publication_date",
        "last_updated",
        "licence",
    )
    @classmethod
    def _optional_str_must_not_be_blank(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            return None
        return value.strip() if value is not None else None


class RAGOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    context: str = Field(min_length=1)
    citations: list[RAGCitation]

    @field_validator("context")
    @classmethod
    def context_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("RAG context cannot be blank.")
        return value.strip()


class RAGTool(CareerTool):
    name: str = "retrieve_career_knowledge"
    description: str = (
        "Searches the career knowledge base for relevant passages about occupations, "
        "skills, certifications, and career paths. Use this when the user asks about "
        "a specific career field and you need grounded background information."
    )
    args_schema: type[BaseModel] = RAGInput

    def run(self, arguments: dict[str, Any], conversation_id: str | None = None) -> ToolResult:
        try:
            parsed = RAGInput(**arguments)
        except Exception:  # noqa: BLE001
            return ToolResult(tool_name=self.name, success=False, error="Invalid knowledge retrieval request.")

        try:
            context, citations = retriever.retrieve(
                query=parsed.query,
                top_k=settings.retrieval_top_k,
                sector=parsed.sector,
                country=parsed.country,
                occupation_code=parsed.occupation_code,
                use_hybrid=parsed.use_hybrid,
            )
        except Exception:  # noqa: BLE001
            return ToolResult(
                tool_name=self.name,
                success=False,
                error="Knowledge retrieval is temporarily unavailable.",
            )

        return ToolResult(
            tool_name=self.name,
            success=True,
            data={
                "context": context,
                "citations": citations,
            },
            citations=citations,
        )
