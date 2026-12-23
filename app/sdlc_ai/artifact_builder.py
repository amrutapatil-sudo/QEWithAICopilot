from __future__ import annotations

import hashlib
import os
import time
import zipfile
from pathlib import Path


_EXCLUDED_DIRS = {".git", ".pytest_cache", "__pycache__", "node_modules", ".venv", "venv"}
_EXCLUDED_NAMES = {"orders.json", ".env", ".env.local"}
_EXCLUDED_SUFFIXES = {".pem", ".key", ".p12", ".pfx"}
_INCLUDED_SUFFIXES = {
    ".bat", ".css", ".feature", ".html", ".js", ".json", ".md", ".py",
    ".ps1", ".pyi", ".toml", ".ts", ".txt", ".xml", ".yaml", ".yml",
}


def create_archive(project_root: Path, destination: Path, timeout_seconds: float) -> tuple[str, str]:
    root = project_root.resolve()
    output_path = destination.resolve()
    if not output_path.is_relative_to(root):
        raise ValueError("Build artifact must be inside the project root.")
    if "reports" not in output_path.parts or "runs" not in output_path.parts:
        raise ValueError("Build artifact must be isolated under a run's reports directory.")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    with zipfile.ZipFile(output_path, "x", compression=zipfile.ZIP_DEFLATED) as archive:
        for current, directories, filenames in os.walk(root, topdown=True, followlinks=False):
            current_path = Path(current)
            directories[:] = sorted(
                name for name in directories
                if name not in _EXCLUDED_DIRS
                and not (current_path / name).is_symlink()
            )
            relative_dir = current_path.relative_to(root)
            if "reports" in relative_dir.parts and "runs" in relative_dir.parts:
                directories[:] = []
                continue
            for filename in sorted(filenames):
                if time.monotonic() - started > timeout_seconds:
                    raise TimeoutError("Build archive exceeded its configured timeout.")
                source = current_path / filename
                if source.is_symlink() or source.resolve() == output_path:
                    continue
                if filename in _EXCLUDED_NAMES or source.suffix.lower() in _EXCLUDED_SUFFIXES:
                    continue
                if any(marker in filename.lower() for marker in ("secret", "credential")):
                    continue
                if source.suffix.lower() not in _INCLUDED_SUFFIXES:
                    continue
                relative = source.relative_to(root)
                archive_name = relative.as_posix()
                info = zipfile.ZipInfo(archive_name, date_time=(1980, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                with source.open("rb") as input_file:
                    archive.writestr(info, input_file.read())
    digest = hashlib.sha256(output_path.read_bytes()).hexdigest()
    return output_path.relative_to(root).as_posix(), digest
