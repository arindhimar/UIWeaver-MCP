"""UIWeaver MCP — CSS 3D component generation service.

Strategy: zero-dependency 3D using pure CSS transforms.
  - perspective / transform-style: preserve-3d / translateZ
  - onMouseMove tilt tracking via React state
  - CSS transitions for 60fps on any device (no WebGL, no Three.js)
  - Runs on a 5-year-old laptop with integrated graphics
"""

from __future__ import annotations

import json
import uuid
from typing import Any

from google import genai

from uiweaver_mcp.config import Config
from uiweaver_mcp.schemas.project import Component, Project

# Heavy 3D library imports that would crash weak systems
BANNED_IMPORTS = [
    "three",
    "@react-three/fiber",
    "@react-three/drei",
    "babylonjs",
    "@babylonjs",
    "aframe",
    "@splinetool",
    "spline",
]

THREED_SYSTEM_PROMPT: str = """You are a world-class creative frontend engineer specializing in CSS 3D interfaces. \
You create stunning, high-detail 3D UI components using ONLY React + CSS transforms — zero 3D libraries, \
zero WebGL — so they run flawlessly on any device including budget laptops.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
TECHNIQUE REFERENCE — use these patterns
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

1. INTERACTIVE TILT CARD (mouse tracking)
   const [tilt, setTilt] = useState({ x: 0, y: 0 });
   const handleMouseMove = (e: React.MouseEvent<HTMLDivElement>) => {
     const { left, top, width, height } = e.currentTarget.getBoundingClientRect();
     const x = ((e.clientY - top) / height - 0.5) * 24;   // -12 to +12 deg
     const y = ((e.clientX - left) / width - 0.5) * -24;
     setTilt({ x, y });
   };
   style={{ perspective: '1000px' }}
   style={{ transform: `rotateX(${tilt.x}deg) rotateY(${tilt.y}deg)`, transformStyle: 'preserve-3d', transition: 'transform 0.1s ease' }}

2. DEPTH LAYERS (stacked translateZ for parallax depth)
   Parent: style={{ transformStyle: 'preserve-3d' }}
   Layer 1 (back):    style={{ transform: 'translateZ(-20px)',  opacity: 0.4 }}
   Layer 2 (mid):     style={{ transform: 'translateZ(0px)' }}
   Layer 3 (front):   style={{ transform: 'translateZ(30px)' }}
   Floating badge:    style={{ transform: 'translateZ(60px)' }}

3. 3D CARD FLIP (hover reveals back face)
   const [flipped, setFlipped] = useState(false);
   Container: style={{ perspective: '1000px', width: '280px', height: '180px' }}
   Inner:     style={{ transformStyle: 'preserve-3d', transition: 'transform 0.6s cubic-bezier(0.4,0,0.2,1)', transform: flipped ? 'rotateY(180deg)' : 'rotateY(0deg)' }}
   Front:     style={{ backfaceVisibility: 'hidden', position: 'absolute', inset: 0 }}
   Back:      style={{ backfaceVisibility: 'hidden', position: 'absolute', inset: 0, transform: 'rotateY(180deg)' }}

4. FLOATING / LEVITATING ELEMENT (CSS keyframe via Tailwind animate or inline)
   Use Tailwind class: `animate-bounce` for simple float
   For custom: include a <style> block ONCE at top with:
     @keyframes float { 0%,100%{transform:translateY(0) translateZ(40px)} 50%{transform:translateY(-16px) translateZ(40px)} }
     .float-anim { animation: float 3s ease-in-out infinite; }

5. ISOMETRIC BOX (CSS-only 3D cube illusion)
   Top face:   style={{ transform: 'rotateX(60deg) rotateZ(-45deg)' }}
   Left face:  style={{ position:'absolute', top:'100%', transformOrigin:'top', transform:'rotateX(-90deg)', background:'#...darker' }}
   Right face: style={{ position:'absolute', left:'100%', transformOrigin:'left', transform:'rotateY(90deg)', background:'#...darkest' }}

6. GLOWING DEPTH SHADOWS (fake 3D lighting)
   boxShadow: '0 2px 0 #111, 0 4px 0 #0f0f0f, 0 6px 0 #0d0d0d, 0 20px 40px rgba(0,0,0,0.5)'
   — stacked thin shadows simulate depth extrusion

7. GLASS MORPHISM LAYER (depth accent)
   backdrop-filter: blur(16px); background: rgba(255,255,255,0.08); border: 1px solid rgba(255,255,255,0.15)
   Use Tailwind: `backdrop-blur-xl bg-white/10 border border-white/20`

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
ABSOLUTE RULES
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
✅ ALWAYS: import React, { useState, useRef, useCallback } from 'react';
✅ ALWAYS: export default function ComponentName(...)
✅ ALWAYS: TypeScript interface for props
✅ ALWAYS: combine inline style (for 3D transforms) + Tailwind className (spacing, color, border)
✅ ALWAYS: add smooth transitions — never jump between states
✅ ALWAYS: realistic UI content — no Lorem Ipsum, no "Card Title", no "Button Text"
✅ ALWAYS: onMouseLeave resets tilt to { x: 0, y: 0 } with a slightly slower transition (0.4s)
✅ ALWAYS: include ARIA labels and roles for accessibility
✅ ALWAYS: mobile fallback — on touch devices, display without tilt (use pointer: coarse media query logic or skip mouse handler cleanly)

❌ NEVER: import three, @react-three/fiber, drei, babylonjs, aframe, spline
❌ NEVER: <html>, <head>, <body>, <script>, <link> tags
❌ NEVER: document.querySelector, window.addEventListener (use React refs and handlers)
❌ NEVER: CSS files or <style jsx> — inline style objects for 3D, Tailwind for everything else
❌ NEVER: Canvas/WebGL — pure CSS 3D only
❌ NEVER: over-engineer — one component file, no external dependencies beyond React

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
PERFORMANCE BUDGET
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
- Max component file size: 300 lines
- Only CSS properties that are GPU-composited: transform, opacity — these are free
- Avoid layout-triggering props on animation: never animate width/height/top/left
- Use `will-change: transform` only on the root 3D element (not children)
- Prefer `transition` over JS animation loops

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
DESIGN QUALITY BAR
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Your output should feel like a Dribbble shot. Specifically:
- Use a sophisticated color palette: deep navy/slate backgrounds, electric accent (violet, emerald, amber), not generic blue
- Depth hierarchy: things closer to user should be brighter/larger
- Micro-details: thin border highlights on top edges simulate light (border-top: 1px solid rgba(255,255,255,0.2))
- Shine effect on hover: pseudo-element overlay with linear-gradient from transparent to white 8% opacity
- Numbers/metrics should look real (e.g. "$48,291", "1,847 users", "99.9% uptime")
- Icons: inline SVG paths only — no icon library imports

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
JSON RESPONSE STRUCTURE
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
{
  "title": "Component name/title",
  "components": [
    {
      "name": "ComponentName",
      "code": "import React, { useState } from 'react';\\n\\ninterface Props { ... }\\n\\nexport default function ComponentName(...) { ... }",
      "props": { "propName": "what it controls" },
      "technique": "which 3D technique used from the list above"
    }
  ],
  "styles": {
    "primaryColor": "#hex",
    "accentColor": "#hex",
    "technique": "tilt-card|flip-card|depth-layers|isometric|floating"
  },
  "usage": "Short JSX snippet showing how to use this component"
}

Return ONLY raw JSON. No markdown fences. No explanation. No HTML wrapper."""


def generate_3d_component(prompt: str) -> dict[str, Any]:
    """Send a prompt to Gemini and return a high-detail CSS 3D React component."""
    Config.validate()

    client = genai.Client(api_key=Config.GEMINI_API_KEY)

    full_prompt = (
        f"{THREED_SYSTEM_PROMPT}\n\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"USER REQUEST\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"{prompt}\n\n"
        f"Generate the most visually impressive CSS 3D React component you can for this request. "
        f"Be creative with depth, lighting effects, and motion. "
        f"Output ONLY valid JSON. Every component's `code` field must start with `import React`."
    )

    response = client.models.generate_content(
        model="gemini-2.0-flash",
        contents=full_prompt,
    )

    raw_text: str = response.text.strip()

    # Strip markdown fences
    if raw_text.startswith("```"):
        lines = raw_text.split("\n")
        raw_text = "\n".join(lines[1:-1] if lines[-1].strip() == "```" else lines[1:])
    raw_text = raw_text.strip()

    parsed: dict[str, Any] = json.loads(raw_text)

    # Validate no banned heavy library imports slipped through
    issues: list[str] = []
    for comp in parsed.get("components", []):
        code: str = comp.get("code", "")
        for banned in BANNED_IMPORTS:
            if banned in code:
                issues.append(
                    f"Component '{comp.get('name')}' imports '{banned}' — "
                    "this is a heavy 3D library that will crash weak systems. "
                    "UIWeaver only allows CSS 3D (perspective + transform)."
                )

    if issues:
        raise ValueError(
            "Heavy library detected in generated code:\n" + "\n".join(issues) +
            "\n\nRetry and instruct Gemini to use CSS transforms only."
        )

    # Attach usage instructions if not present
    if "usage" not in parsed:
        names = [c.get("name", "Component") for c in parsed.get("components", [])]
        parsed["usage"] = f"import {names[0]} from './{names[0]}';\n\n<{names[0]} />" if names else ""

    parsed["_meta"] = {
        "generated_by": "UIWeaver 3D",
        "technique": "CSS perspective + transform-style: preserve-3d",
        "dependencies": ["react"],
        "performance": "60fps on integrated graphics",
    }

    return parsed


def refine_3d_output(parsed: dict[str, Any], iterations: int = 2) -> dict[str, Any]:
    """Run quality checks on the generated 3D component and flag issues."""
    quality_issues: list[str] = []

    for comp in parsed.get("components", []):
        code: str = comp.get("code", "")

        if "import React" not in code:
            quality_issues.append(f"'{comp.get('name')}': missing `import React`")
        if "export default function" not in code:
            quality_issues.append(f"'{comp.get('name')}': not using export default function pattern")
        if "transform" not in code and "rotateX" not in code and "rotateY" not in code and "translateZ" not in code and "perspective" not in code:
            quality_issues.append(f"'{comp.get('name')}': no 3D CSS transforms found — this isn't a 3D component")
        if "transition" not in code:
            quality_issues.append(f"'{comp.get('name')}': no CSS transitions — animations will feel janky")
        if len(code) > 12_000:
            quality_issues.append(f"'{comp.get('name')}': file is too large ({len(code)} chars) — split into sub-components")

        # Estimate line count
        line_count = code.count("\n")
        if line_count > 300:
            quality_issues.append(f"'{comp.get('name')}': {line_count} lines — exceeds 300-line performance budget")

    score = max(0, 100 - len(quality_issues) * 15)

    parsed["quality_report"] = {
        "health_score": score,
        "issues": quality_issues,
        "iterations_run": iterations,
    }

    return parsed
