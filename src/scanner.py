"""Recursive PDF file discovery with safe per-directory error isolation."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any


def scan_pdfs(folder_path: str | Path) -> list[Path]:
    """Recursively discover all PDF files in the given folder.

    Preserves the original signature and return type (sorted list of Paths).
    """
    folder = Path(folder_path)

    if not folder.exists():
        raise FileNotFoundError(f"Folder not found: {folder}")

    discovered, _ = scan_pdfs_detailed(folder)
    return [item["source_path"] for item in discovered]


def scan_pdfs_detailed(
    folder_path: str | Path,
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """Recursively discover PDFs while capturing file metadata and directory walk errors.

    Returns ``(discovered_records, scan_errors)`` without crashing on permission
    or broken-symlink errors inside subdirectories.
    """
    folder = Path(folder_path)
    if not folder.exists():
        raise FileNotFoundError(f"Folder not found: {folder}")
    if not folder.is_dir():
        raise NotADirectoryError(f"Expected directory for PDF scanning, got: {folder}")

    discovered: list[dict[str, Any]] = []
    scan_errors: list[dict[str, str]] = []

    def _on_walk_error(err: OSError) -> None:
        scan_errors.append(
            {
                "path": str(getattr(err, "filename", "") or folder),
                "error_type": type(err).__name__,
                "error_message": str(err),
            }
        )

    for root, dirs, files in os.walk(folder, onerror=_on_walk_error, followlinks=False):
        dirs.sort()
        for fname in sorted(files):
            if not fname.lower().endswith(".pdf"):
                continue
            full_path = Path(root) / fname
            try:
                if not full_path.is_file():
                    scan_errors.append(
                        {
                            "path": str(full_path),
                            "error_type": "NotAFileError",
                            "error_message": "Path is not a regular file",
                        }
                    )
                    continue
                stat = full_path.stat()
                discovered.append(
                    {
                        "filename": full_path.name,
                        "source_path": full_path,
                        "relative_path": str(full_path.relative_to(folder)),
                        "size_bytes": int(stat.st_size),
                    }
                )
            except OSError as exc:
                scan_errors.append(
                    {
                        "path": str(full_path),
                        "error_type": type(exc).__name__,
                        "error_message": str(exc),
                    }
                )

    discovered.sort(key=lambda item: str(item["source_path"]).lower())
    return discovered, scan_errors
