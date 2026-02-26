"""UIWeaver MCP — Health score calculation."""

from __future__ import annotations

SEVERITY_PENALTIES: dict[str, int] = {
    "high": 10,
    "medium": 5,
    "low": 2,
}


def calculate_health_score(issues: list[dict]) -> int:
    """Calculate health score (0–100) by deducting per-issue severity penalties."""
    total_penalty: int = sum(
        SEVERITY_PENALTIES.get(issue.get("severity", ""), 0)
        for issue in issues
    )
    return max(0, 100 - total_penalty)
