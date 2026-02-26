"""UIWeaver MCP — Model Context Protocol Server.

Exposes nine tools to Claude Desktop:
  1. generate_ui_tool          — prompt → production-ready React+Tailwind code
  2. analyze_ui_tool           — component code → issues + health score
  3. refine_ui_tool            — component code → auto-fixed code
  4. scan_project              — folder path → reads all components + analysis
  5. preview_changes           — shows diff before touching any files
  6. apply_changes             — writes updated components to disk
  7. generate_3d_tool          — prompt → high-detail CSS 3D React component (zero WebGL)
  8. search_and_embed_3d       — query → searches Sketchfab, returns ready-to-use React component
  9. integrate_frontend_backend — frontend + backend folders + API spec → integrated frontend code
"""

from __future__ import annotations

import json
from typing import Any

from mcp.server.fastmcp import FastMCP

from uiweaver_mcp.config import Config
from uiweaver_mcp.services.gemini_service import generate_ui
from uiweaver_mcp.services.analysis_service import analyze_project
from uiweaver_mcp.services.refinement_service import refine_project
from uiweaver_mcp.utils.scoring import calculate_health_score
from uiweaver_mcp.schemas.project import Project, Component, Page
from uiweaver_mcp.services.file_service import (
    scan_project_folder,
    write_file,
    build_diff,
)
from uiweaver_mcp.services.threed_service import (
    generate_3d_component,
    refine_3d_output,
)
from uiweaver_mcp.services.model_search_service import (
    search_sketchfab,
    build_search_result,
)
from uiweaver_mcp.services.integration_service import run_integration

# Initialize the MCP server
mcp = FastMCP(
    "UIWeaver",
    description="Generate production-ready React + Tailwind CSS UI from natural language prompts.",
)


@mcp.tool()
def generate_ui_tool(prompt: str) -> str:
    """Generate a complete React + Tailwind CSS UI project from a text prompt.

    Each component is a proper React functional component with TypeScript interfaces,
    JSX markup, and Tailwind classes — ready to drop into a Next.js or Vite project.
    NO plain HTML files are generated.

    Args:
        prompt: A description of the UI you want to build.
                Be specific about layout, sections, and purpose.
                Example: "A SaaS dashboard with a dark sidebar, metric cards showing
                          revenue/users/churn, a line chart area, and a recent-activity feed"

    Returns:
        JSON string containing the full project with pages, React components (each with
        full JSX + Tailwind code), styles, and a health score.
    """
    Config.validate()

    # Generate UI via Gemini
    project: Project = generate_ui(prompt)

    # Analyze and refine
    result: dict[str, Any] = refine_project(project, max_iterations=2)

    output: dict[str, Any] = {
        "title": result["project"].title,
        "framework": result["project"].framework,
        "health_score": result["health_score"],
        "iterations": result["iterations"],
        "pages": [],
        "components": [],
        "styles": result["project"].styles,
    }

    for page in result["project"].pages:
        output["pages"].append({
            "name": page.name,
            "path": page.path,
            "components": [c.name for c in page.components],
        })

    for comp in result["project"].components:
        output["components"].append({
            "name": comp.name,
            "code": comp.code,
            "props": comp.props,
        })

    output["issues_remaining"] = result["issues_remaining"]

    return json.dumps(output, indent=2)


@mcp.tool()
def analyze_ui_tool(code: str, component_name: str = "Component") -> str:
    """Analyze a React component for accessibility, size, and styling issues.

    Args:
        code: The React component code to analyze.
        component_name: Name of the component (for reporting).

    Returns:
        JSON string with issues found and a health score.
    """
    component: Component = Component(id="input", name=component_name, code=code)
    project: Project = Project(
        id="analysis",
        title="Analysis",
        framework="react",
        components=[component],
    )

    issues: list[dict] = analyze_project(project)
    score: int = calculate_health_score(issues)

    return json.dumps({
        "component": component_name,
        "health_score": score,
        "issues": issues,
    }, indent=2)


@mcp.tool()
def refine_ui_tool(code: str, component_name: str = "Component", max_iterations: int = 3) -> str:
    """Auto-fix issues in a React component (accessibility, size).

    Args:
        code: The React component code to refine.
        component_name: Name of the component.
        max_iterations: Maximum refinement cycles (default: 3).

    Returns:
        JSON string with the refined code, health score, and fix details.
    """
    component: Component = Component(id="input", name=component_name, code=code)
    project: Project = Project(
        id="refinement",
        title="Refinement",
        framework="react",
        components=[component],
    )

    result: dict[str, Any] = refine_project(project, max_iterations=max_iterations)

    return json.dumps({
        "component": component_name,
        "refined_code": result["project"].components[0].code,
        "health_score": result["health_score"],
        "iterations": result["iterations"],
        "issues_remaining": result["issues_remaining"],
    }, indent=2)


@mcp.tool()
def scan_project(folder_path: str) -> str:
    """Scan an existing React/Next.js project folder, read all components, and analyze them.

    Args:
        folder_path: Absolute path to the project folder.
                     Example: "C:/Users/Arin/my-project" or "/home/user/my-app"

    Returns:
        JSON string with all components found, their code, issues, and overall health score.
    """
    try:
        files: list[dict] = scan_project_folder(folder_path)
    except (FileNotFoundError, NotADirectoryError) as e:
        return json.dumps({"error": str(e)})

    if not files:
        return json.dumps({"error": "No component files (.tsx, .jsx, .ts, .js) found in folder."})

    # Build a temporary project for analysis
    components: list[Component] = [
        Component(id=f"file-{i}", name=f["name"], code=f["code"], meta={"file_path": f["file_path"]})
        for i, f in enumerate(files)
    ]
    project: Project = Project(id="scanned", title="Scanned Project", framework="react", components=components)

    issues: list[dict] = analyze_project(project)
    score: int = calculate_health_score(issues)

    result: dict[str, Any] = {
        "folder": folder_path,
        "total_files": len(files),
        "health_score": score,
        "total_issues": len(issues),
        "files": [
            {
                "name": f["name"],
                "path": f["file_path"],
                "size": f["size"],
                "issues": [i for i in issues if i.get("component") == f["name"]],
            }
            for f in files
        ],
    }
    return json.dumps(result, indent=2)


@mcp.tool()
def preview_changes(folder_path: str, component_name: str, new_code: str) -> str:
    """Preview what changes would be made to a component before applying them.

    Shows a diff of original vs updated code WITHOUT writing anything to disk.

    Args:
        folder_path: Absolute path to the project folder.
        component_name: The name of the component file to update (without extension).
                        Example: "Sidebar" or "HeroSection"
        new_code: The new/updated React+Tailwind component code.

    Returns:
        JSON string with the diff preview and affected file path.
    """
    try:
        files: list[dict] = scan_project_folder(folder_path)
    except (FileNotFoundError, NotADirectoryError) as e:
        return json.dumps({"error": str(e)})

    match: dict | None = next(
        (f for f in files if f["name"].lower() == component_name.lower()), None
    )

    if match is None:
        return json.dumps({
            "status": "new_file",
            "message": f"'{component_name}' not found. It will be created as a new file.",
            "suggested_path": f"{folder_path}/components/{component_name}.tsx",
            "new_code": new_code,
        })

    diff: str = build_diff(match["code"], new_code, match["file_path"])

    return json.dumps({
        "status": "update",
        "file": match["file_path"],
        "full_path": match["full_path"],
        "diff": diff,
        "original_size": len(match["code"]),
        "new_size": len(new_code),
    }, indent=2)


@mcp.tool()
def apply_changes(full_file_path: str, new_code: str) -> str:
    """Write updated component code to disk after previewing changes.

    Always run preview_changes first to confirm the diff before calling this.

    Args:
        full_file_path: The full absolute path to the file to write.
                        Use the 'full_path' value returned by preview_changes.
        new_code: The final React+Tailwind component code to write.

    Returns:
        JSON string confirming success or describing the error.
    """
    try:
        write_file(full_file_path, new_code)
        return json.dumps({
            "status": "success",
            "file": full_file_path,
            "bytes_written": len(new_code.encode("utf-8")),
            "message": f"File written successfully: {full_file_path}",
        }, indent=2)
    except Exception as e:
        return json.dumps({"status": "error", "message": str(e)})


@mcp.tool()
def generate_3d_tool(prompt: str) -> str:
    """Generate a high-detail, lightweight CSS 3D React component — runs on any device.

    Uses CSS perspective + transform-style: preserve-3d + translateZ to create stunning
    3D visuals WITHOUT Three.js, WebGL, or any heavy library. The component runs at 60fps
    on integrated graphics and cheap laptops because it only uses GPU-composited CSS properties
    (transform + opacity).

    3D techniques available (describe what you want):
      - Interactive tilt card  — tilts in 3D as mouse moves over it
      - 3D flip card           — hover/click to flip and reveal the back face
      - Depth layers           — multiple translateZ layers creating parallax depth
      - Floating/levitating    — element bobbing in 3D space
      - Isometric box          — CSS-only isometric cube with shaded faces
      - Glowing depth extrusion — stacked box shadows simulate 3D extrusion

    Args:
        prompt: Describe the 3D component you want. Be specific about:
                - What type of 3D effect (tilt, flip, floating, isometric, depth layers)
                - What content it should show (stat card, login form, product showcase, etc.)
                - Color scheme and mood (dark/light, accent colors)
                Example: "An interactive tilt card showing monthly revenue with a glowing
                          violet accent, floating badge showing +12% growth, dark slate background"

    Returns:
        JSON string with the React component code, usage snippet, quality report,
        and performance metadata. The component has zero external dependencies beyond React.
    """
    Config.validate()

    try:
        result: dict[str, Any] = generate_3d_component(prompt)
        result = refine_3d_output(result, iterations=2)
    except ValueError as e:
        return json.dumps({"error": str(e), "tip": "Retry with a more specific prompt describing the 3D effect you want."})
    except Exception as e:
        return json.dumps({"error": f"Generation failed: {e}"})

    # Build clean output
    output: dict[str, Any] = {
        "title": result.get("title", "3D Component"),
        "technique": result.get("styles", {}).get("technique", "css-3d"),
        "dependencies": result.get("_meta", {}).get("dependencies", ["react"]),
        "performance": result.get("_meta", {}).get("performance", "60fps on integrated graphics"),
        "usage": result.get("usage", ""),
        "quality_report": result.get("quality_report", {}),
        "components": [
            {
                "name": c.get("name"),
                "technique": c.get("technique", ""),
                "props": c.get("props", {}),
                "code": c.get("code"),
            }
            for c in result.get("components", [])
        ],
        "styles": result.get("styles", {}),
    }

    return json.dumps(output, indent=2)


@mcp.tool()
def search_and_embed_3d(query: str, pick: int = 0) -> str:
    """Search Sketchfab for a real 3D model and return a ready-to-use React component.

    Searches Sketchfab's public database of millions of free 3D models (.glb/.obj),
    finds the best match, and generates TWO React components:
      1. Iframe embed   — works IMMEDIATELY, zero npm installs, drop it in and it renders
      2. model-viewer   — Google's web component with AR support, needs the .glb file

    The output includes:
      - The React component code (ready to paste into your project)
      - The direct download link for the .glb file
      - Step-by-step setup instructions
      - A recommendation on which component to use first

    Args:
        query: What 3D model you're looking for.
               Examples: "raspberry pi board", "wooden chair", "spaceship",
                         "human heart anatomy", "iphone 15", "coffee cup"
        pick:  Which search result to use (0 = most liked, 1 = second result, etc.).
               If the first result isn't what you wanted, retry with pick=1 or pick=2.

    Returns:
        JSON with two React components (iframe_embed and model_viewer), the model's
        Sketchfab page, download link, license info, and polygon count.
    """
    Config.validate()  # ensure env is sane

    try:
        results = search_sketchfab(query, limit=max(pick + 1, 5))
    except RuntimeError as e:
        return json.dumps({
            "error": str(e),
            "tip": "Check your internet connection. Sketchfab API is public and requires no key.",
        })

    if not results:
        return json.dumps({
            "error": f"No downloadable 3D models found for '{query}' on Sketchfab.",
            "tip": "Try a broader search term, e.g. 'pi computer board' instead of 'raspberry pi 4 model b'.",
        })

    if pick >= len(results):
        pick = len(results) - 1

    model = results[pick]
    payload = build_search_result(query, model)

    return json.dumps(payload, indent=2)


@mcp.tool()
def integrate_frontend_backend(
    frontend_folder: str,
    backend_folder: str,
    api_spec: str,
    apply: bool = False,
    output_folder: str = "",
) -> str:
    """Connect a React/Next.js frontend to a real backend API by replacing dummy data.

    Scans the frontend for hardcoded/dummy data (arrays of fake objects, hardcoded IDs,
    placeholder strings), scans the backend for API route definitions, then uses Gemini
    to rewrite each frontend file — replacing dummy data with real fetch() calls,
    TypeScript interfaces, loading states, and error handling.

    Supports backend frameworks: Express, FastAPI, Flask, Django, Fastify.

    Args:
        frontend_folder: Absolute path to the React/Next.js project root.
                         Example: "C:/Users/Arin/my-app/frontend"

        backend_folder:  Absolute path to the backend project root.
                         Example: "C:/Users/Arin/my-app/backend"

        api_spec:        The API specification. Can be:
                         - OpenAPI/Swagger JSON (paste the whole thing)
                         - Plain text description of endpoints:
                           "GET /api/users → returns list of {id, name, email}\n
                            POST /api/users → body: {name, email}, returns created user\n
                            GET /api/users/:id → returns single user"
                         - Just endpoint paths if the backend routes were auto-detected

        apply:           false (default) = DRY RUN. Show diffs only, write nothing.
                         true = Actually write the integrated files to disk.
                         ALWAYS do a dry run first to review the changes.

        output_folder:   Where to write the integrated files (only used when apply=true).
                         Leave empty to overwrite files in-place in frontend_folder.
                         Example: "C:/Users/Arin/my-app/frontend-integrated"

    Returns:
        JSON with:
          - backend routes found (auto-detected)
          - list of frontend files that had dummy data
          - for each file: diff showing exactly what changed + full integrated code
          - env vars to add to .env.local
          - next steps
    """
    try:
        result: dict[str, Any] = run_integration(
            frontend_folder=frontend_folder,
            backend_folder=backend_folder,
            api_spec=api_spec,
            output_folder=output_folder or None,
            dry_run=not apply,
        )
    except Exception as e:
        return json.dumps({"error": str(e)})

    # For dry runs, strip the full integrated_code out of the top-level response
    # to avoid overwhelming the context — user can ask for a specific file's code
    if not apply:
        for integration in result.get("integrations", []):
            code = integration.get("integrated_code", "")
            integration["integrated_code_preview"] = (
                code[:800] + "\n... (truncated — ask for full code of this file)" if len(code) > 800 else code
            )
            integration.pop("integrated_code", None)

    return json.dumps(result, indent=2)


if __name__ == "__main__":
    mcp.run()
