"""UIWeaver MCP — File system service for reading/writing project files."""

from __future__ import annotations

import os
from pathlib import Path

# Component file extensions to scan
COMPONENT_EXTENSIONS: set[str] = {".tsx", ".jsx", ".ts", ".js"}

# Directories to skip
SKIP_DIRS: set[str] = {
    "node_modules", ".next", ".git", "dist", "build",
    ".turbo", "coverage", "__pycache__", ".cache",
}


def scan_project_folder(folder_path: str) -> list[dict]:
    """Recursively scan a folder and return all component files with their code."""
    root: Path = Path(folder_path)

    if not root.exists():
        raise FileNotFoundError(f"Folder not found: {folder_path}")

    if not root.is_dir():
        raise NotADirectoryError(f"Not a directory: {folder_path}")

    components: list[dict] = []

    for file_path in root.rglob("*"):
        # Skip unwanted directories
        if any(skip in file_path.parts for skip in SKIP_DIRS):
            continue

        if file_path.suffix not in COMPONENT_EXTENSIONS:
            continue

        try:
            code: str = file_path.read_text(encoding="utf-8")
            rel_path: str = str(file_path.relative_to(root))

            components.append({
                "name": file_path.stem,
                "file_path": rel_path,
                "full_path": str(file_path),
                "extension": file_path.suffix,
                "code": code,
                "size": len(code),
            })
        except (UnicodeDecodeError, PermissionError):
            continue

    return components


def write_file(file_path: str, code: str) -> None:
    """Write code to a file, creating directories if needed."""
    path: Path = Path(file_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(code, encoding="utf-8")


def build_diff(original: str, updated: str, file_path: str) -> str:
    """Build a human-readable diff between original and updated code."""
    if original == updated:
        return "No changes."

    orig_lines: list[str] = original.splitlines()
    new_lines: list[str] = updated.splitlines()

    diff_lines: list[str] = [f"--- {file_path} (original)", f"+++ {file_path} (updated)", ""]

    for orig, new in zip(orig_lines, new_lines):
        if orig != new:
            diff_lines.append(f"- {orig}")
            diff_lines.append(f"+ {new}")

    added: int = max(0, len(new_lines) - len(orig_lines))
    removed: int = max(0, len(orig_lines) - len(new_lines))

    if added:
        diff_lines.append(f"\n+{added} lines added")
    if removed:
        diff_lines.append(f"\n-{removed} lines removed")

    return "\n".join(diff_lines)
