# LawEaseLM — Legal PDF Ingestion Pipeline

A modular Python 3.11 batch pipeline for discovering, deduplicating, extracting, validating, and chunking legal PDF documents into structured CSV outputs and diagnostic reports.

---

## Project Objective

Manually processing large collections of legal judgments (court orders, petitions, and scanned filings) is error-prone because real-world PDFs vary widely—containing multi-column layouts, mixed text/scanned pages, embedded OCR noise, password protection, or corrupted files.

This pipeline scales PyMuPDF-based legal PDF ingestion with **page-level error isolation**, **SHA-256 deduplication**, **checkpointed resumability**, **CSV exports**, and **automated fault-injection testing**—without silently skipping partial documents or fabricating missing text.

---

## Pipeline Flow

```text
documents/ (recursive scan)
        │
        ▼
  PDF Discovery (scanner.py)
        │  ├─ isolates directory permission / unreadable file errors
        ▼
  SHA-256 Hashing & Deduplication (deduplication.py)
        │  ├─ assigns deterministic document_id: {stem}_{sha256[:12]}
        │  └─ tracks exact duplicates without aborting batch
        ▼
  Page-by-Page PyMuPDF Extraction (pdf_extractor.py)
        │  ├─ detects encrypted, 0-page, corrupted, and >50 MB PDFs
        │  ├─ isolates per-page exceptions (never aborts remaining pages)
        │  └─ uses block extraction + whitespace normalization
        ▼
  Page & Document Validation (validator.py)
        │  ├─ classifies pages: extracted_ok | low_text | empty | suspected_scanned | garbled | page_error
        │  └─ flags requires_ocr_review=True when image-only pages lack text (no OCR claimed)
        ▼
  Resumable Checkpointing & Safe Outputs (registry.py)
        │  ├─ JSONL checkpointing (logs/pdf_ingestion_checkpoint.jsonl)
        │  └─ archives previous CSVs/reports before atomic replacement
        ▼
  Structured CSVs & Diagnostic Reports (main.py)
     ├─ data/processed/pdf_document_results.csv
     ├─ data/processed/pdf_extracted_content.csv
     ├─ data/processed/pdf_failed_and_partial.csv
     └─ reports/pdf_ingestion_report.{txt,json}
```

---

## Verified 53-PDF Scale Test Results

Tested on **53 real legal PDFs** (`50` 2023 English Supreme Court of India judgments + `3` local sample PDFs including `scanned_document.pdf`) using Python 3.11.9:

| Metric | Result |
|---|---:|
| PDFs discovered | 53 |
| Unique PDFs | 53 |
| Exact duplicates | 0 |
| Successful PDFs | 53 |
| Failed / Partial PDFs | 0 |
| Total pages inspected | 1,294 |
| Valid extracted pages | 1,294 (100%) |
| Total extracted characters | 2,879,961 |
| Total generated chunks | 3,781 |
| Total processing time | 10.45s |

### Fault-Injection Test Coverage (`tests/test_pdf_pipeline.py`)

Verified via `pytest`:
- Valid multi-page PDF extraction and chunking
- Exact SHA-256 duplicate detection across nested directories
- Mixed text + image-only scanned PDF (`partial_success` preserves valid pages while flagging scanned pages)
- Fully image-only scanned PDF (`suspected_scanned_ocr_needed`)
- AES-256 password-protected PDF (`password_protected`)
- Corrupted byte stream & 0-byte PDF (`corrupted_pdf`)
- Checkpoint resumption and automatic output archiving on re-runs

---

## Output CSV Schemas

### 1. Document-Level CSV (`data/processed/pdf_document_results.csv`)
One row per discovered PDF (sorted by `relative_path`, `filename`):

| Column | Description |
|---|---|
| `document_id` | Deterministic ID (`{stem}_{sha256[:12]}`) |
| `filename`, `relative_path`, `source_path` | File identity and location |
| `file_size_bytes`, `file_hash` | File size and SHA-256 digest |
| `processing_status` | `success`, `partial_success`, `suspected_scanned_ocr_needed`, `password_protected`, `corrupted_pdf`, `empty_pdf`, `duplicate`, `file_access_error` |
| `total_pages`, `successfully_extracted_pages` | Total and valid page counts |
| `failed_pages`, `empty_pages`, `suspected_scanned_pages`, `low_text_pages`, `garbled_pages` | Comma-separated 1-based page numbers needing attention |
| `total_extracted_characters`, `total_chunks`, `avg_chars_per_page` | Extraction volume metrics |
| `extraction_method`, `is_large_pdf`, `requires_ocr_review`, `processed_at_utc`, `error_message` | Processing metadata and exact error details |

### 2. Chunk/Page-Level CSV (`data/processed/pdf_extracted_content.csv`)
One row per extracted chunk (plus marker rows for empty/scanned/failed pages so no page is silently dropped):

`document_id`, `filename`, `relative_path`, `page_number`, `total_pages`, `chunk_index`, `chunk_id`, `extraction_status`, `text_length`, `word_count`, `extracted_text`

### 3. Failed & Partial CSV (`data/processed/pdf_failed_and_partial.csv`)
Filtered subset of `pdf_document_results.csv` containing all non-`success` documents for quick manual review.

---

## Repository Structure

```text
Legal-VectorDB-Research/
├── config.py                     # Central paths, page thresholds, and PdfIngestionConfig
├── pytest.ini                    # Pytest test discovery settings
├── requirements.txt              # Dependencies (PyMuPDF, pandas, pytest)
├── documents/                    # Input PDFs (gitignored)
├── data/
│   └── processed/                # Generated document & chunk CSV outputs
├── reports/                      # Human-readable & JSON ingestion reports
├── src/
│   ├── __init__.py
│   ├── logging_utils.py          # Timestamped console + file logger
│   ├── scanner.py                # Fault-tolerant recursive PDF scanner
│   ├── deduplication.py          # Safe SHA-256 hashing & duplicate mapping
│   ├── pdf_extractor.py          # PyMuPDF block extractor + page-level error isolation
│   ├── validator.py              # Page/document classification & OCR-review flagging
│   ├── chunker.py                # Page-wise overlapping chunker (1000 chars / 150 overlap)
│   ├── registry.py               # JSONL checkpointing & atomic archiving safeguards
│   ├── main.py                   # Batch CLI orchestrator
│   ├── embedder.py               # Reserved placeholder (out of current scope)
│   ├── vector_store.py           # Reserved placeholder (out of current scope)
│   └── reporter.py               # Reserved placeholder (out of current scope)
├── tests/
│   └── test_pdf_pipeline.py      # Automated batch & fault-injection tests
└── logs/                         # Runtime logs & checkpoints (gitignored)
```

---

## Setup & Execution (Windows 11 / PowerShell)

1. **Activate the project virtual environment (`venv`):**
   ```powershell
   .\venv\Scripts\Activate.ps1
   python -c "import sys; print(sys.executable)"
   ```

2. **Install dependencies inside `venv`:**
   ```powershell
   pip install -r requirements.txt
   ```

3. **Run the PDF ingestion pipeline:**
   ```powershell
   # Process all PDFs in documents/ (resumes from checkpoint, archives prior outputs)
   python -m src.main

   # Smoke test with first N PDFs
   python -m src.main --limit 5

   # Reprocess all PDFs from scratch
   python -m src.main --force

   # Overwrite outputs in place without creating archive backups
   python -m src.main --no-archive
   ```

4. **Run automated tests:**
   ```powershell
   python -m pytest tests -v
   ```

---

## Current Limitations & Next Steps

- **No OCR engine integrated:** Pure image-only pages are detected (`image_count > 0` with empty/low text) and marked `requires_ocr_review=True` for a separate OCR stage. Pre-OCRed PDFs (such as `scanned_document.pdf`) extract via their embedded text layer and preserve any source OCR noise around stamps/signatures.
- **Layout headers preserved verbatim:** Supreme Court Reports margin letters (`A–H`) and running page headers/footers remain in `extracted_text` prior to downstream cleaning.
- **Fixed-window page chunking:** `create_chunks()` uses 1,000-character windows with 150-character overlap per page. Paragraph/sentence-aware cross-page chunking, OCR integration, embedding generation, and vector database ingestion are reserved for subsequent stages.
