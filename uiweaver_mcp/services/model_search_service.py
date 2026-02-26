"""UIWeaver MCP — 3D Model Search + React Component Generator.

Workflow:
  1. Hit Sketchfab's public search API (no API key required)
  2. Find the best matching free/downloadable model
  3. Generate two ready-to-use React components:
       a) Iframe embed  — works immediately, zero npm installs
       b) model-viewer  — Google's web component, needs `npm i @google/model-viewer`
  4. Return download link so user can grab the .glb themselves
"""

from __future__ import annotations

import json
import urllib.request
import urllib.parse
import urllib.error
from typing import Any


SKETCHFAB_SEARCH_URL = "https://api.sketchfab.com/v3/search"


def search_sketchfab(query: str, limit: int = 5) -> list[dict[str, Any]]:
    """Search Sketchfab for free downloadable 3D models matching the query.

    Uses Sketchfab's public REST API — no authentication required.

    Returns:
        List of model dicts, sorted by popularity (most liked first).
    """
    params = urllib.parse.urlencode({
        "type": "models",
        "q": query,
        "downloadable": "true",
        "sort_by": "-likeCount",
        "count": limit,
    })

    url = f"{SKETCHFAB_SEARCH_URL}?{params}"
    headers = {"User-Agent": "UIWeaver-MCP/1.0 (model search tool)"}

    req = urllib.request.Request(url, headers=headers)

    try:
        with urllib.request.urlopen(req, timeout=10) as response:
            data = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"Sketchfab API error {e.code}: {e.reason}") from e
    except urllib.error.URLError as e:
        raise RuntimeError(f"Network error reaching Sketchfab: {e.reason}") from e
    except json.JSONDecodeError as e:
        raise RuntimeError(f"Sketchfab returned invalid JSON: {e}") from e

    results = data.get("results", [])
    if not results:
        return []

    models: list[dict[str, Any]] = []
    for m in results:
        uid: str = m.get("uid", "")
        # Best thumbnail
        thumbnails = m.get("thumbnails", {}).get("images", [])
        thumb_url: str = thumbnails[0].get("url", "") if thumbnails else ""

        # License
        license_info = m.get("license") or {}
        license_label: str = license_info.get("label", "Unknown")

        models.append({
            "uid": uid,
            "name": m.get("name", "Unnamed Model"),
            "author": (m.get("user") or {}).get("displayName", "Unknown"),
            "like_count": m.get("likeCount", 0),
            "face_count": m.get("faceCount", 0),
            "license": license_label,
            "thumbnail": thumb_url,
            "view_url": f"https://sketchfab.com/3d-models/{m.get('slug', uid)}",
            "download_page": f"https://sketchfab.com/3d-models/{m.get('slug', uid)}#download",
            "embed_url": f"https://sketchfab.com/models/{uid}/embed?autostart=1&ui_controls=1&ui_infos=0&ui_watermark=0&camera=0",
        })

    return models


def generate_model_viewer_component(model: dict[str, Any], glb_variable: str = "MODEL_URL") -> str:
    """Generate a React component using @google/model-viewer.

    This component loads once the user has downloaded the .glb file and
    either hosts it or imports it locally.
    """
    name: str = model["name"]
    safe_name: str = "".join(c for c in name.title() if c.isalnum()) or "Model3DViewer"
    author: str = model["author"]
    license_label: str = model["license"]
    view_url: str = model["view_url"]

    return f"""import React from 'react';

// Required: npm install @google/model-viewer
// Then add this to your index.html <head>:
//   <script type="module" src="https://ajax.googleapis.com/ajax/libs/model-viewer/4.0.0/model-viewer.min.js"></script>
// OR import in your entry file:
//   import '@google/model-viewer';

// ── Put your downloaded .glb path here ─────────────────────────────────────
// 1. Download the .glb from: {view_url}#download
// 2. Place it in your /public folder
// 3. Update the path below
const {glb_variable} = '/models/{safe_name.lower()}.glb';
// ───────────────────────────────────────────────────────────────────────────

// Tell TypeScript about the custom element
declare global {{
  namespace JSX {{
    interface IntrinsicElements {{
      'model-viewer': React.DetailedHTMLProps<
        React.HTMLAttributes<HTMLElement> & {{
          src?: string;
          alt?: string;
          poster?: string;
          'auto-rotate'?: boolean | string;
          'camera-controls'?: boolean | string;
          'shadow-intensity'?: string;
          'environment-image'?: string;
          exposure?: string;
          ar?: boolean | string;
          'ar-modes'?: string;
          loading?: string;
        }},
        HTMLElement
      >;
    }}
  }}
}}

interface {safe_name}Props {{
  /** Override the .glb source URL */
  src?: string;
  /** Height of the viewer. Defaults to 480px */
  height?: string;
  /** Background color of the viewer container */
  backgroundColor?: string;
}}

/**
 * {safe_name} — Interactive 3D Model Viewer
 *
 * Model: "{name}"
 * Author: {author}
 * License: {license_label}
 * Source: {view_url}
 *
 * Features: mouse orbit, pinch-to-zoom, auto-rotate, AR on mobile
 */
export default function {safe_name}({{
  src = {glb_variable},
  height = '480px',
  backgroundColor = '#0f0f14',
}}: {safe_name}Props) {{
  return (
    <div
      className="relative w-full rounded-2xl overflow-hidden border border-white/10"
      style={{ backgroundColor }}
      role="img"
      aria-label="{name} — interactive 3D model"
    >
      {{/* Model attribution badge */}}
      <div className="absolute top-3 left-3 z-10 flex items-center gap-2 bg-black/60 backdrop-blur-sm px-3 py-1.5 rounded-full">
        <span className="text-xs text-white/70 font-medium">{name}</span>
        <span className="text-white/30 text-xs">·</span>
        <span className="text-xs text-white/40">{author}</span>
      </div>

      {{/* Controls hint */}}
      <div className="absolute bottom-3 right-3 z-10 text-xs text-white/30 bg-black/40 backdrop-blur-sm px-2 py-1 rounded-lg">
        Drag to rotate · Scroll to zoom
      </div>

      {{/* The actual 3D viewer */}}
      <model-viewer
        src={{src}}
        alt="{name} 3D model"
        auto-rotate
        camera-controls
        shadow-intensity="1.2"
        exposure="0.9"
        environment-image="neutral"
        loading="lazy"
        ar
        ar-modes="webxr scene-viewer quick-look"
        style={{{{ width: '100%', height }}}}
      />
    </div>
  );
}}
"""


def generate_iframe_embed_component(model: dict[str, Any]) -> str:
    """Generate a React component using Sketchfab's iframe embed.

    Works immediately — no npm install, no file download needed.
    """
    name: str = model["name"]
    safe_name: str = "".join(c for c in name.title() if c.isalnum()) or "SketchfabEmbed"
    safe_name += "Embed"
    author: str = model["author"]
    license_label: str = model["license"]
    embed_url: str = model["embed_url"]
    view_url: str = model["view_url"]

    return f"""import React, {{ useState }} from 'react';

/**
 * {safe_name} — Sketchfab 3D Embed (zero dependencies, works immediately)
 *
 * Model: "{name}"
 * Author: {author}
 * License: {license_label}
 * Source: {view_url}
 *
 * No npm installs required — uses Sketchfab's iframe embed.
 * Mouse: orbit | Scroll: zoom | Right-click: pan
 */

interface {safe_name}Props {{
  /** Height of the embed iframe. Defaults to 480px */
  height?: string;
  /** Show the model info panel below the viewer */
  showInfo?: boolean;
}}

export default function {safe_name}({{
  height = '480px',
  showInfo = true,
}}: {safe_name}Props) {{
  const [loaded, setLoaded] = useState(false);

  return (
    <div className="w-full rounded-2xl overflow-hidden border border-white/10 bg-gray-950">
      {{/* Loading skeleton */}}
      {{!loaded && (
        <div
          className="w-full flex items-center justify-center bg-gray-900 animate-pulse"
          style={{{{ height }}}}
        >
          <div className="text-center">
            <div className="w-12 h-12 rounded-full border-2 border-violet-500/40 border-t-violet-500 animate-spin mx-auto mb-3" />
            <p className="text-sm text-gray-400">Loading 3D model…</p>
          </div>
        </div>
      )}}

      {{/* Sketchfab embed */}}
      <iframe
        title="{name} — 3D model"
        src="{embed_url}"
        allow="autoplay; fullscreen; xr-spatial-tracking"
        allowFullScreen
        onLoad={{() => setLoaded(true)}}
        style={{{{
          width: '100%',
          height,
          border: 'none',
          display: loaded ? 'block' : 'none',
        }}}}
      />

      {{/* Model info bar */}}
      {{showInfo && (
        <div className="flex items-center justify-between px-4 py-3 border-t border-white/5">
          <div>
            <p className="text-sm font-medium text-white">{name}</p>
            <p className="text-xs text-gray-500">by {author} · {license_label}</p>
          </div>
          <a
            href="{view_url}"
            target="_blank"
            rel="noopener noreferrer"
            className="text-xs text-violet-400 hover:text-violet-300 transition-colors"
            aria-label="View on Sketchfab"
          >
            View on Sketchfab ↗
          </a>
        </div>
      )}}
    </div>
  );
}}
"""


def build_search_result(query: str, model: dict[str, Any]) -> dict[str, Any]:
    """Assemble the full result payload for a model search."""
    iframe_component = generate_iframe_embed_component(model)
    model_viewer_component = generate_model_viewer_component(model)

    return {
        "query": query,
        "model_found": {
            "name": model["name"],
            "author": model["author"],
            "license": model["license"],
            "likes": model["like_count"],
            "polygon_count": model["face_count"],
            "thumbnail": model["thumbnail"],
            "sketchfab_page": model["view_url"],
            "download_page": model["download_page"],
        },
        "components": {
            "iframe_embed": {
                "description": "✅ Works immediately — drop it in and it renders. No downloads, no npm installs.",
                "npm_required": [],
                "code": iframe_component,
            },
            "model_viewer": {
                "description": "⭐ Better quality — full control over lighting, AR, shadows. Requires downloading the .glb.",
                "npm_required": ["@google/model-viewer"],
                "setup_steps": [
                    f"1. Download the .glb file from: {model['download_page']}",
                    "2. Place it in your /public/models/ folder",
                    "3. Run: npm install @google/model-viewer",
                    "4. Add to your index.html <head>: <script type=\"module\" src=\"https://ajax.googleapis.com/ajax/libs/model-viewer/4.0.0/model-viewer.min.js\"></script>",
                    "5. Import and use the component",
                ],
                "code": model_viewer_component,
            },
        },
        "recommendation": (
            "Start with the iframe_embed component — it works instantly. "
            "Switch to model_viewer once you have the .glb file for better visual quality and AR support."
        ),
    }
