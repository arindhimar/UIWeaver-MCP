"""UIWeaver MCP — Project schemas."""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any


@dataclass
class Component:
    """A single UI component (e.g. Sidebar, StatsCard)."""
    id: str
    name: str
    code: str = ""
    props: dict[str, Any] = field(default_factory=dict)
    meta: dict[str, Any] = field(default_factory=dict)


@dataclass
class Page:
    """A page in the generated UI project."""
    id: str
    name: str
    path: str
    components: list[Component] = field(default_factory=list)


@dataclass
class Project:
    """The full generated UI project."""
    id: str
    title: str
    framework: str = "react"
    pages: list[Page] = field(default_factory=list)
    components: list[Component] = field(default_factory=list)
    styles: dict[str, Any] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Convert to a plain dict for JSON serialization."""
        return asdict(self)
