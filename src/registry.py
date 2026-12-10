"""Checkpoint registry and safe output-archiving utilities for batch PDF ingestion."""

from __future__ import annotations

import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from config import PDF_CHECKPOINT_FILE
from src.logging_utils import get_logger

logger = get_logger("registry")


def checkpoint_key(file_hash: str, source_path: str | Path) -> str:
    """Stable lookup key combining SHA-256 hash (when available) and normalized path."""
    norm_path = str(Path(source_path)).lower()
    return f"{file_hash}::{norm_path}" if file_hash else f"nohash::{norm_path}"


class PdfCheckpointRegistry:
    """Append-only JSONL checkpoint store for resumable PDF batch runs."""

    def __init__(self, checkpoint_path: Path | None = None) -> None:
        self.checkpoint_path = Path(checkpoint_path or PDF_CHECKPOINT_FILE)

    def load_completed(self) -> dict[str, dict[str, Any]]:
        """Load previously completed document records keyed by ``checkpoint_key``."""
        if not self.checkpoint_path.exists():
            return {}

        entries: dict[str, dict[str, Any]] = {}
        try:
            with self.checkpoint_path.open("r", encoding="utf-8") as handle:
                for line_num, line in enumerate(handle, start=1):
                    raw = line.strip()
                    if not raw:
                        continue
                    try:
                        obj = json.loads(raw)
                        key = obj.get("checkpoint_key")
                        if key:
                            entries[key] = obj
                    except json.JSONDecodeError as exc:
                        logger.warning(
                            "Ignoring corrupted checkpoint line %d in %s: %s",
                            line_num,
                            self.checkpoint_path,
                            exc,
                        )
        except OSError as exc:
            logger.warning("Could not read checkpoint %s: %s", self.checkpoint_path, exc)
        return entries

    def reset(self) -> None:
        """Archive existing checkpoint before starting a forced clean run."""
        if self.checkpoint_path.exists():
            archive_existing_file(self.checkpoint_path)
            self.checkpoint_path.unlink(missing_ok=True)

    def record(self, doc_summary: dict[str, Any], content_rows: list[dict[str, Any]]) -> None:
        """Append one processed document's result and extracted content rows to checkpoint."""
        self.checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
        key = checkpoint_key(
            str(doc_summary.get("file_hash") or ""),
            str(doc_summary.get("source_path") or ""),
        )
        payload = {
            "checkpoint_key": key,
            "recorded_at_utc": datetime.now(timezone.utc).isoformat(),
            "document_summary": doc_summary,
            "content_rows": content_rows,
        }
        with self.checkpoint_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(payload, ensure_ascii=False, default=str) + "\n")


def archive_existing_file(target_path: Path) -> Path | None:
    """Copy an existing output file to ``<parent>/archive/<stem>_<timestamp><suffix>`` before replacement."""
    if not target_path.exists():
        return None
    archive_dir = target_path.parent / "archive"
    archive_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_path = archive_dir / f"{target_path.stem}_{stamp}{target_path.suffix}"
    counter = 1
    while backup_path.exists():
        backup_path = archive_dir / f"{target_path.stem}_{stamp}_{counter}{target_path.suffix}"
        counter += 1
    shutil.copy2(target_path, backup_path)
    logger.info("Archived previous output %s -> %s", target_path.name, backup_path)
    return backup_path


def atomic_write_text(
    target_path: Path,
    content: str,
    encoding: str = "utf-8",
    archive_existing: bool = True,
) -> Path | None:
    """Safely write text via temp file, archiving any existing target first."""
    target_path.parent.mkdir(parents=True, exist_ok=True)
    backup = archive_existing_file(target_path) if archive_existing else None
    tmp_path = target_path.with_suffix(target_path.suffix + ".tmp")
    tmp_path.write_text(content, encoding=encoding)
    tmp_path.replace(target_path)
    return backup
