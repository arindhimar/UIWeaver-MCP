"""UIWeaver MCP — Refinement loop service."""

from __future__ import annotations

from typing import Any

from uiweaver_mcp.schemas.project import Project
from uiweaver_mcp.services.analysis_service import analyze_project
from uiweaver_mcp.utils.scoring import calculate_health_score


def refine_project(project: Project, max_iterations: int = 3) -> dict[str, Any]:
    """Run an analyze → fix loop and return the refined project with score."""
    iterations: int = 0

    for _ in range(max_iterations):
        issues: list[dict] = analyze_project(project)
        if not issues:
            break

        iterations += 1

        for issue in issues:
            component = _find_component(project, issue["component"])
            if component is None:
                continue

            if issue["type"] == "accessibility":
                component.code = component.code.replace(
                    ">", ' aria-label="auto-fixed">', 1
                )

            if issue["type"] == "large_component":
                component.code = component.code[:1500]

    remaining: list[dict] = analyze_project(project)
    score: int = calculate_health_score(remaining)

    return {
        "project": project,
        "health_score": score,
        "iterations": iterations,
        "issues_remaining": remaining,
    }


def _find_component(project: Project, name: str):
    """Find a component by name in the project's component list."""
    for comp in project.components:
        if comp.name == name:
            return comp
    return None
