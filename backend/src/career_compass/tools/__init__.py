"""Tool registry: instantiates and looks up career tools by name."""

from career_compass.tools.external_api import ExternalAPITool
from career_compass.tools.grounding_tool import GroundingTool
from career_compass.tools.job_analysis import JobAnalysisTool
from career_compass.tools.rag_tool import RAGTool
from career_compass.tools.roadmap import RoadmapTool
from career_compass.tools.skills_gap import SkillsGapTool

TOOL_REGISTRY = {
    JobAnalysisTool().name: JobAnalysisTool(),
    SkillsGapTool().name: SkillsGapTool(),
    RoadmapTool().name: RoadmapTool(),
    ExternalAPITool().name: ExternalAPITool(),
    RAGTool().name: RAGTool(),
    GroundingTool().name: GroundingTool(),
}

TOOL_NAMES = list(TOOL_REGISTRY.keys())

__all__ = ["TOOL_NAMES", "TOOL_REGISTRY"]
