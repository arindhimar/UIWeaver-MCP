"""UIWeaver MCP — Frontend ↔ Backend Integration Service.

Workflow:
  1. Scan frontend folder: find pages/components with hardcoded dummy data
  2. Scan backend folder: extract all API route definitions (Express, FastAPI, Flask, Django)
  3. Cross-reference with user-supplied API spec (OpenAPI JSON or plain text)
  4. Send each frontend file to Gemini with full context:
       "Here is the file with dummy data, here are the real endpoints, here is the API spec.
        Replace every piece of dummy data with a proper API call. Add loading/error states."
  5. Return: diff per file + fully integrated code + write-ready output
"""

from __future__ import annotations

import json
import os
import re
import uuid
from pathlib import Path
from typing import Any

from google import genai

from uiweaver_mcp.config import Config
from uiweaver_mcp.services.file_service import build_diff, write_file

# ─── Framework-specific route detection patterns ─────────────────────────────

# Express.js / Node:  router.get('/path', handler) | app.post('/api/users', ...)
EXPRESS_ROUTE_RE = re.compile(
    r"""(?:router|app)\s*\.\s*(get|post|put|patch|delete|all)\s*\(\s*['"`]([^'"`]+)['"`]""",
    re.IGNORECASE,
)

# FastAPI / Flask decorators: @app.get('/path') | @router.post('/users')
PYTHON_ROUTE_RE = re.compile(
    r"""@(?:app|router|bp|blueprint)\s*\.\s*(get|post|put|patch|delete|route)\s*\(\s*['"`]([^'"`]+)['"`]""",
    re.IGNORECASE,
)

# Django urls.py: path('route/', view) | re_path(r'^route/', view)
DJANGO_PATH_RE = re.compile(
    r"""(?:path|re_path)\s*\(\s*r?['"`]([^'"`]+)['"`]\s*,\s*(\w+)""",
    re.IGNORECASE,
)

# Dummy data patterns in frontend files
DUMMY_DATA_PATTERNS = [
    # Hardcoded arrays of objects: const items = [{id: 1, ...}, ...]
    re.compile(r"const\s+\w+\s*=\s*\[\s*\{[^;]{20,}\}\s*\]", re.DOTALL),
    # useState with object/array literals as initial value
    re.compile(r"useState\s*\(\s*\[[\s\S]{10,?}\]\s*\)", re.DOTALL),
    # Hardcoded placeholder strings
    re.compile(r"""['"`](?:placeholder|dummy|mock|fake|sample|test\s+data|lorem)""", re.IGNORECASE),
    # TODO/FIXME comments about API
    re.compile(r"//\s*(?:TODO|FIXME|HACK|XXX).*(?:api|endpoint|backend|fetch|real\s+data)", re.IGNORECASE),
    # Hardcoded numeric IDs that look like seeds: id: 1, id: 2
    re.compile(r"\bid\s*:\s*[1-9]\b"),
]

INTEGRATION_SYSTEM_PROMPT = """You are a senior full-stack engineer integrating a React/Next.js frontend with a REST API backend.

You will be given:
1. A frontend file (React/TypeScript) that contains DUMMY/HARDCODED data
2. A list of real API endpoints from the backend
3. An API specification describing what each endpoint accepts and returns

YOUR TASK:
Replace every piece of dummy/hardcoded data with real API calls. Produce the complete, final, working file.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
INTEGRATION RULES
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
1. USE fetch() or axios — if axios is already imported in the file, keep using it. Otherwise use fetch.
2. ALWAYS add a loading state: const [loading, setLoading] = useState(true)
3. ALWAYS add an error state: const [error, setError] = useState<string | null>(null)
4. ALWAYS wrap API calls in useEffect with proper dependency array
5. ALWAYS handle errors with try/catch — never leave unhandled promise rejections
6. USE environment variables for the API base URL:
   const API_BASE = process.env.NEXT_PUBLIC_API_URL ?? 'http://localhost:8000';
   (use NEXT_PUBLIC_ prefix for Next.js, REACT_APP_ for CRA/Vite)
7. REPLACE all hardcoded arrays with state initialized as empty array: useState<Type[]>([])
8. REPLACE all hardcoded single objects with state initialized as null: useState<Type | null>(null)
9. ADD TypeScript interfaces matching the API response shapes (infer from the spec)
10. KEEP all existing UI/JSX structure — only change data sources and add loading/error UI
11. ADD loading skeleton: show a subtle spinner or skeleton while data loads
12. ADD error display: a small red banner if the API call fails
13. PRESERVE all existing imports, just add what's needed
14. If a form submits data, wire POST/PUT/PATCH to the correct endpoint
15. Use React Query (if already in the project) or plain useEffect — match the project's existing pattern

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
LOADING SKELETON PATTERN (use this exact pattern)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
if (loading) return (
  <div className="animate-pulse space-y-4 p-6">
    {[...Array(3)].map((_, i) => (
      <div key={i} className="h-16 bg-gray-200 rounded-xl" />
    ))}
  </div>
);

if (error) return (
  <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-600">
    {error}
  </div>
);

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
OUTPUT FORMAT
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Return ONLY a JSON object:
{
  "file": "relative/path/to/file.tsx",
  "integrated_code": "// complete file contents here",
  "changes_summary": ["bullet list of what was changed"],
  "new_interfaces": ["TypeScript interface names added"],
  "env_vars_needed": ["NEXT_PUBLIC_API_URL=http://localhost:8000"],
  "api_calls_added": [
    { "method": "GET", "endpoint": "/api/users", "trigger": "on component mount" }
  ]
}

Return ONLY raw JSON. No markdown. No explanation."""


def _detect_framework(folder: str) -> str:
    """Detect the backend framework from the folder contents."""
    folder_path = Path(folder)

    # Check package.json for Express/Fastify/Hapi
    pkg = folder_path / "package.json"
    if pkg.exists():
        try:
            data = json.loads(pkg.read_text(encoding="utf-8"))
            deps = {**data.get("dependencies", {}), **data.get("devDependencies", {})}
            if "express" in deps:
                return "express"
            if "fastify" in deps:
                return "fastify"
            if "hapi" in deps or "@hapi/hapi" in deps:
                return "hapi"
            if "koa" in deps:
                return "koa"
        except Exception:
            pass

    # Check Python files
    py_files = list(folder_path.rglob("*.py"))
    if py_files:
        all_code = ""
        for f in py_files[:10]:
            try:
                all_code += f.read_text(encoding="utf-8", errors="ignore")
            except Exception:
                pass
        if "from fastapi" in all_code or "import fastapi" in all_code:
            return "fastapi"
        if "from flask" in all_code or "import flask" in all_code:
            return "flask"
        if "django" in all_code.lower():
            return "django"

    return "unknown"


def scan_backend_routes(folder: str) -> list[dict[str, Any]]:
    """Walk the backend folder and extract all API route definitions."""
    folder_path = Path(folder)
    if not folder_path.exists():
        raise FileNotFoundError(f"Backend folder not found: {folder}")

    framework = _detect_framework(folder)
    routes: list[dict[str, Any]] = []

    SKIP_DIRS = {"node_modules", ".git", "__pycache__", ".next", "dist", "build", "venv", ".venv", "uiweaver"}
    CODE_EXTS = {".js", ".ts", ".mjs", ".cjs", ".py"}

    for root, dirs, files in os.walk(folder):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for fname in files:
            ext = Path(fname).suffix.lower()
            if ext not in CODE_EXTS:
                continue
            fpath = Path(root) / fname
            try:
                code = fpath.read_text(encoding="utf-8", errors="ignore")
            except Exception:
                continue

            rel_path = str(fpath.relative_to(folder_path))

            # Express / Node
            for m in EXPRESS_ROUTE_RE.finditer(code):
                routes.append({
                    "method": m.group(1).upper(),
                    "path": m.group(2),
                    "file": rel_path,
                    "framework": framework or "express",
                })

            # FastAPI / Flask decorators
            for m in PYTHON_ROUTE_RE.finditer(code):
                method = m.group(1).upper()
                if method == "ROUTE":
                    method = "GET"
                routes.append({
                    "method": method,
                    "path": m.group(2),
                    "file": rel_path,
                    "framework": framework or "python",
                })

            # Django urls.py
            if "urls.py" in fname.lower():
                for m in DJANGO_PATH_RE.finditer(code):
                    routes.append({
                        "method": "GET/POST",
                        "path": "/" + m.group(1).lstrip("/"),
                        "file": rel_path,
                        "framework": "django",
                    })

    # Deduplicate
    seen: set[tuple[str, str]] = set()
    unique: list[dict[str, Any]] = []
    for r in routes:
        key = (r["method"], r["path"])
        if key not in seen:
            seen.add(key)
            unique.append(r)

    return unique


def scan_frontend_for_dummy_data(folder: str) -> list[dict[str, Any]]:
    """Find frontend files that contain dummy/hardcoded data patterns."""
    folder_path = Path(folder)
    if not folder_path.exists():
        raise FileNotFoundError(f"Frontend folder not found: {folder}")

    SKIP_DIRS = {"node_modules", ".git", "__pycache__", ".next", "dist", "build", ".turbo"}
    CODE_EXTS = {".tsx", ".jsx", ".ts", ".js"}

    results: list[dict[str, Any]] = []

    for root, dirs, files in os.walk(folder):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for fname in files:
            ext = Path(fname).suffix.lower()
            if ext not in CODE_EXTS:
                continue
            fpath = Path(root) / fname
            try:
                code = fpath.read_text(encoding="utf-8", errors="ignore")
            except Exception:
                continue

            matches: list[str] = []
            for pat in DUMMY_DATA_PATTERNS:
                found = pat.findall(code)
                if found:
                    # Store a short excerpt only
                    for f in found[:2]:
                        excerpt = str(f)[:80].replace("\n", " ").strip()
                        matches.append(excerpt)

            if matches:
                rel_path = str(fpath.relative_to(folder_path))
                results.append({
                    "name": fname,
                    "file_path": rel_path,
                    "full_path": str(fpath),
                    "code": code,
                    "size": len(code),
                    "dummy_indicators": matches[:5],
                })

    return results


def integrate_file_with_gemini(
    file_info: dict[str, Any],
    routes: list[dict[str, Any]],
    api_spec: str,
    client: Any,
) -> dict[str, Any]:
    """Ask Gemini to replace dummy data in one file with real API calls."""

    routes_text = "\n".join(
        f"  {r['method']:8s} {r['path']}   (in {r['file']})"
        for r in routes
    )

    prompt = f"""{INTEGRATION_SYSTEM_PROMPT}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
FRONTEND FILE TO INTEGRATE
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
File: {file_info['file_path']}
Size: {file_info['size']} chars

```tsx
{file_info['code']}
```

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
BACKEND API ENDPOINTS AVAILABLE
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
{routes_text if routes_text.strip() else "  (No routes auto-detected — use the API spec below)"}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
API SPECIFICATION (provided by user)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
{api_spec}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Now produce the integrated version. Return ONLY the JSON object."""

    response = client.models.generate_content(
        model="gemini-2.0-flash",
        contents=prompt,
    )

    raw = response.text.strip()
    if raw.startswith("```"):
        lines = raw.split("\n")
        raw = "\n".join(lines[1:-1] if lines[-1].strip() == "```" else lines[1:])
    raw = raw.strip()

    try:
        result = json.loads(raw)
    except json.JSONDecodeError:
        # Gemini sometimes wraps in extra text — try to extract JSON block
        start = raw.find("{")
        end = raw.rfind("}") + 1
        if start != -1 and end > start:
            result = json.loads(raw[start:end])
        else:
            raise ValueError(f"Gemini returned non-JSON response for {file_info['file_path']}")

    # Always set the correct file path
    result["file"] = file_info["file_path"]
    result["original_code"] = file_info["code"]
    result["diff"] = build_diff(
        file_info["code"],
        result.get("integrated_code", ""),
        file_info["file_path"],
    )

    return result


def run_integration(
    frontend_folder: str,
    backend_folder: str,
    api_spec: str,
    output_folder: str | None = None,
    dry_run: bool = True,
) -> dict[str, Any]:
    """Full integration pipeline: scan → integrate → (optionally write)."""
    Config.validate()
    client = genai.Client(api_key=Config.GEMINI_API_KEY)

    # Step 1: Scan backend for routes
    try:
        routes = scan_backend_routes(backend_folder)
    except FileNotFoundError as e:
        return {"error": str(e)}

    # Step 2: Scan frontend for dummy data
    try:
        dummy_files = scan_frontend_for_dummy_data(frontend_folder)
    except FileNotFoundError as e:
        return {"error": str(e)}

    if not dummy_files:
        return {
            "status": "nothing_to_integrate",
            "message": (
                "No dummy data patterns detected in the frontend folder. "
                "Either the files are already integrated, or the data patterns "
                "don't match known dummy-data signatures. "
                "Try passing specific file paths manually."
            ),
            "routes_found": routes,
        }

    # Step 3: Integrate each file via Gemini
    integration_results: list[dict[str, Any]] = []
    errors: list[str] = []

    for file_info in dummy_files:
        try:
            result = integrate_file_with_gemini(file_info, routes, api_spec, client)
            integration_results.append(result)
        except Exception as e:
            errors.append(f"{file_info['file_path']}: {e}")

    # Step 4: Optionally write to output folder
    files_written: list[str] = []
    if not dry_run and integration_results:
        base_out = Path(output_folder or frontend_folder)
        for r in integration_results:
            if "integrated_code" in r and r["integrated_code"]:
                out_path = str(base_out / r["file"])
                try:
                    write_file(out_path, r["integrated_code"])
                    files_written.append(out_path)
                except Exception as e:
                    errors.append(f"Write failed for {r['file']}: {e}")

    return {
        "status": "dry_run" if dry_run else "applied",
        "summary": {
            "frontend_folder": frontend_folder,
            "backend_folder": backend_folder,
            "backend_framework": _detect_framework(backend_folder),
            "routes_found": len(routes),
            "files_with_dummy_data": len(dummy_files),
            "files_integrated": len(integration_results),
            "files_written": len(files_written),
            "errors": errors,
        },
        "backend_routes": routes,
        "integrations": [
            {
                "file": r["file"],
                "changes_summary": r.get("changes_summary", []),
                "api_calls_added": r.get("api_calls_added", []),
                "env_vars_needed": r.get("env_vars_needed", []),
                "new_interfaces": r.get("new_interfaces", []),
                "diff": r.get("diff", ""),
                "integrated_code": r.get("integrated_code", ""),
            }
            for r in integration_results
        ],
        "next_steps": (
            [
                "Review the diffs in each integration's 'diff' field",
                "If happy, call integrate_frontend_backend again with apply=true to write files",
                f"Add these env vars to your .env.local: "
                + ", ".join(
                    set(v for r in integration_results for v in r.get("env_vars_needed", []))
                ),
            ]
            if dry_run
            else [
                f"Files written: {files_written}",
                "Restart your dev server to see the changes",
                "Test each page — check browser network tab for real API calls",
            ]
        ),
    }
