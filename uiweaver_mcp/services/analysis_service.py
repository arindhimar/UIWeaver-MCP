"""UIWeaver MCP — Project analysis service."""

from __future__ import annotations

import uuid

from uiweaver_mcp.schemas.project import Project


def analyze_project(project: Project) -> list[dict]:
    """Analyze a project's components and return a list of issues."""
    issues: list[dict] = []

    for component in project.components:
        if "aria-" not in component.code:
            issues.append({
                "id": uuid.uuid4().hex,
                "type": "accessibility",
                "severity": "high",
                "component": component.name,
                "description": f"Component '{component.name}' is missing aria attributes.",
            })

        if len(component.code) > 2000:
            issues.append({
                "id": uuid.uuid4().hex,
                "type": "large_component",
                "severity": "medium",
                "component": component.name,
                "description": f"Component '{component.name}' code exceeds 2000 characters. Consider splitting.",
            })

        if "className" not in component.code and "tailwind" not in component.code.lower():
            issues.append({
                "id": uuid.uuid4().hex,
                "type": "missing_styling",
                "severity": "low",
                "component": component.name,
                "description": f"Component '{component.name}' may be missing Tailwind CSS classes.",
            })

    return issues
