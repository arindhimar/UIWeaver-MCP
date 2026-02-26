"""UIWeaver MCP — Gemini UI generation service."""

from __future__ import annotations

import json
import uuid
from typing import Any

from google import genai

from uiweaver_mcp.config import Config
from uiweaver_mcp.schemas.project import Component, Page, Project

SYSTEM_PROMPT: str = """You are a senior product designer and React engineer at a top-tier startup. You write React components that look like they came from a real product — not a tutorial or an AI demo.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
OUTPUT FORMAT — CRITICAL
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Every component MUST follow this exact pattern:

import React, { useState } from 'react';

interface ButtonProps {
  label: string;
  onClick?: () => void;
  variant?: 'primary' | 'ghost';
}

export default function Button({ label, onClick, variant = 'primary' }: ButtonProps) {
  return (
    <button
      onClick={onClick}
      aria-label={label}
      className={`px-4 py-2 rounded-lg font-medium transition-all duration-200 focus:outline-none focus:ring-2 focus:ring-offset-2 ${
        variant === 'primary'
          ? 'bg-indigo-600 text-white hover:bg-indigo-700 focus:ring-indigo-500'
          : 'text-gray-600 hover:bg-gray-100 focus:ring-gray-400'
      }`}
    >
      {label}
    </button>
  );
}

RULES — YOU MUST FOLLOW ALL OF THESE:
1. ALWAYS start with `import React` — this is a React component, not HTML
2. ALWAYS use `export default function ComponentName(...)` — named exports only
3. ALWAYS include a TypeScript interface for props
4. ALWAYS use JSX — never return raw HTML strings
5. NEVER use `document.`, `window.`, `innerHTML`, or any DOM APIs
6. NEVER output a plain HTML file — `<html>`, `<head>`, `<body>` tags are FORBIDDEN
7. ALWAYS use Tailwind CSS classes — zero inline styles, zero <style> tags

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
DESIGN RULES — make it look real, not AI
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
- Pick ONE strong accent color and use it consistently (not generic blue #3B82F6)
- Use a neutral gray scale for backgrounds: slate-50, gray-100, not pure white
- Typography: mix font-sizes intentionally — one hero headline (text-4xl/5xl font-bold tracking-tight), body text (text-base text-gray-600 leading-relaxed)
- Spacing: use padding and gap with intention — p-6/p-8 for cards, gap-4/gap-6 for grids
- Cards: use shadow-sm border border-gray-200 rounded-xl — NOT shadow-2xl or over-the-top effects
- Buttons: always have hover AND focus states, never just a colored box
- Interactive elements: use transition-all duration-200 for smooth feel
- Avatars, icons, images: use realistic placeholder patterns (first letter initials, heroicons-style SVG shapes)
- Layouts: use CSS grid or flexbox thoughtfully — avoid centering everything
- Empty states: include them where appropriate with a subtle icon and helpful text
- Use real copy — not "Lorem Ipsum" or "placeholder text". Write realistic UI copy.
- Micro-interactions: add hover:-translate-y-0.5 on cards, scale-95 on button press
- Dark sections: use slate-900 or gray-950 with white text for hero sections

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
JSON RESPONSE STRUCTURE
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
{
  "title": "Project title",
  "pages": [
    {
      "name": "Page name",
      "path": "/route-path",
      "components": ["ComponentName1", "ComponentName2"]
    }
  ],
  "components": [
    {
      "name": "ComponentName",
      "code": "import React ... export default function ComponentName(...) { return ( <JSX here> ); }",
      "props": {"propName": "what it does"}
    }
  ],
  "styles": {
    "primaryColor": "#hex — your chosen accent color",
    "fontFamily": "Inter or similar"
  }
}

Return ONLY the raw JSON object. No markdown fences. No explanation. No HTML wrapper."""


def generate_ui(prompt: str) -> Project:
    """Send a prompt to Gemini and return a structured Project with React components."""
    Config.validate()

    client = genai.Client(api_key=Config.GEMINI_API_KEY)

    full_prompt = (
        f"{SYSTEM_PROMPT}\n\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"USER REQUEST\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"{prompt}\n\n"
        f"Remember: output ONLY valid JSON. Every component's `code` field must be a "
        f"complete React functional component starting with `import React`."
    )

    response = client.models.generate_content(
        model="gemini-2.0-flash",
        contents=full_prompt,
    )

    raw_text: str = response.text.strip()

    # Strip any markdown code fences Gemini may add despite instructions
    if raw_text.startswith("```"):
        lines = raw_text.split("\n")
        # Remove first line (```json or ```) and last line (```)
        raw_text = "\n".join(lines[1:-1] if lines[-1].strip() == "```" else lines[1:])
    raw_text = raw_text.strip()

    parsed: dict[str, Any] = json.loads(raw_text)

    # Validate components are React, not HTML
    for comp in parsed.get("components", []):
        code: str = comp.get("code", "")
        if code.lstrip().lower().startswith(("<!doctype", "<html", "<head", "<body")):
            raise ValueError(
                f"Component '{comp.get('name')}' is plain HTML — Gemini ignored the React instruction. "
                "Retry the prompt with 'Use generate_ui_tool' and emphasize 'React component'."
            )

    return _build_project(parsed, prompt)


def _build_project(data: dict[str, Any], prompt: str) -> Project:
    """Convert Gemini's JSON response into a Project dataclass."""
    components: list[Component] = []
    for i, comp in enumerate(data.get("components", [])):
        components.append(Component(
            id=f"comp-{uuid.uuid4().hex[:8]}",
            name=comp.get("name", f"Component{i}"),
            code=comp.get("code", ""),
            props=comp.get("props", {}),
            meta={"generated": True},
        ))

    pages: list[Page] = []
    for i, page in enumerate(data.get("pages", [])):
        page_component_names: list[str] = page.get("components", [])
        page_components: list[Component] = [
            c for c in components if c.name in page_component_names
        ]
        pages.append(Page(
            id=f"page-{uuid.uuid4().hex[:8]}",
            name=page.get("name", f"Page{i}"),
            path=page.get("path", f"/page-{i}"),
            components=page_components,
        ))

    return Project(
        id=f"proj-{uuid.uuid4().hex[:8]}",
        title=data.get("title", "Generated UI"),
        framework="react",
        pages=pages,
        components=components,
        styles=data.get("styles", {}),
        metadata={"source": "gemini", "prompt": prompt},
    )
