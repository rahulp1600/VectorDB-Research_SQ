"""Central configuration for the LawEaseLM batch PDF ingestion pipeline."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

PROJECT_ROOT: Path = Path(__file__).resolve().parent

DATA_DIR: Path = PROJECT_ROOT / "data"
DATA_PROCESSED_DIR: Path = DATA_DIR / "processed"
REPORTS_DIR: Path = PROJECT_ROOT / "reports"
LOGS_DIR: Path = PROJECT_ROOT / "logs"
TESTS_DIR: Path = PROJECT_ROOT / "tests"
DATABASE_DIR: Path = PROJECT_ROOT / "database"
DOCUMENTS_DIR: Path = PROJECT_ROOT / "documents"

PDF_INGESTION_LOG_FILE: Path = LOGS_DIR / "pdf_ingestion.log"
PDF_CHECKPOINT_FILE: Path = LOGS_DIR / "pdf_ingestion_checkpoint.jsonl"
PDF_DOCUMENT_RESULTS_CSV: Path = DATA_PROCESSED_DIR / "pdf_document_results.csv"
PDF_EXTRACTED_CONTENT_CSV: Path = DATA_PROCESSED_DIR / "pdf_extracted_content.csv"
PDF_FAILED_PARTIAL_CSV: Path = DATA_PROCESSED_DIR / "pdf_failed_and_partial.csv"
PDF_INGESTION_REPORT_TXT: Path = REPORTS_DIR / "pdf_ingestion_report.txt"
PDF_INGESTION_REPORT_JSON: Path = REPORTS_DIR / "pdf_ingestion_report.json"


@dataclass(frozen=True)
class PdfIngestionConfig:
    """Configuration for batch PDF discovery, validation, extraction, and CSV export."""

    input_dir: Path = field(default_factory=lambda: DOCUMENTS_DIR)
    min_valid_page_chars: int = 50
    large_pdf_warning_mb: float = 50.0
    max_garbled_ratio: float = 0.05
    chunk_size: int = 1000
    chunk_overlap: int = 150
    extraction_method: str = "pymupdf_blocks"
    archive_existing_outputs: bool = True
    resume_from_checkpoint: bool = True


def ensure_project_directories() -> None:
    """Create required runtime directories if they do not exist."""
    for directory in (
        DATA_PROCESSED_DIR,
        REPORTS_DIR,
        LOGS_DIR,
        TESTS_DIR,
        DATABASE_DIR,
        DOCUMENTS_DIR,
    ):
        directory.mkdir(parents=True, exist_ok=True)
