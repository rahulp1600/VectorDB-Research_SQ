# Legal Document Ingestion Pipeline

A Python-based prototype for automating the ingestion and preprocessing of legal PDF documents in preparation for vector database storage and semantic retrieval.

The project focuses on building a structured, repeatable pipeline that can process large collections of legal PDFs while tracking duplicates, validating extracted text, and preserving document-level and page-level references.

## Project Objective

Manually processing thousands of legal PDFs is time-consuming and difficult to maintain consistently.

This project explores an automated approach for:

- Discovering PDF documents from a directory.
- Detecting exact duplicate files.
- Extracting text while preserving page numbers.
- Validating extracted content.
- Splitting extracted text into overlapping chunks.
- Preparing structured chunks for future embedding and vector database storage.

The intended use case is a legal document collection containing 35,000+ PDFs. The current implementation is a proof of concept tested on two sample PDFs, not a benchmark of the full collection.

## Current Pipeline

```text
Legal PDF Documents
        |
        v
   PDF Scanner
        |
        v
 Duplicate Detection
     (SHA-256)
        |
        v
   Text Extraction
      (PyMuPDF)
        |
        v
 Extraction Validation
        |
        v
    Text Chunking
        |
        v
  Future: Embeddings
        |
        v
  Future: Vector Database
```

## Implemented Features

| Component | Description | Status |
|---|---|---|
| PDF Scanner | Discovers PDF files in the documents directory | Implemented |
| Duplicate Detection | Uses SHA-256 hashes to detect exact duplicate files | Implemented |
| PDF Extraction | Extracts page-wise text using PyMuPDF | Implemented |
| Extraction Validation | Identifies empty and low-text pages | Implemented |
| Text Chunking | Creates overlapping chunks while preserving page references | Implemented |
| Embedding Generation | Converts chunks into numerical vectors | Planned |
| Vector Database | Stores and retrieves embedded chunks | Planned |
| Ingestion Registry | Tracks document processing states and failures | Planned |

## Project Structure

```text
Legal-VectorDB-Research/
│
├── documents/              # Place input PDFs here
│   └── .gitkeep
│
├── src/
│   ├── __init__.py
│   ├── main.py
│   ├── scanner.py
│   ├── deduplication.py
│   ├── pdf_extractor.py
│   ├── validator.py
│   ├── chunker.py
│   ├── embedder.py          # Future implementation
│   ├── vector_store.py      # Future implementation
│   └── reporter.py          # Future implementation
│
├── database/                # Reserved for future database files
├── logs/                    # Reserved for processing logs
├── requirements.txt
├── .gitignore
└── README.md
```

## Technology Stack

- **Python 3.11** – Pipeline implementation
- **PyMuPDF** – PDF text extraction
- **hashlib (SHA-256)** – Exact duplicate detection
- **pathlib** – File and directory handling

## Setup and Execution

### 1. Clone the repository

```bash
git clone YOUR_GITHUB_REPOSITORY_URL
cd Legal-VectorDB-Research
```

### 2. Create a virtual environment

Windows PowerShell:

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
```

Linux/macOS:

```bash
python3 -m venv venv
source venv/bin/activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Add legal PDF documents

Place the PDFs you are authorized to process inside:

```text
documents/
```

The sample PDFs used during development are not included in this repository.

### 5. Run the pipeline

From the project root:

```bash
python -m src.main
```

The pipeline reports:

- Number of PDFs discovered
- Number of unique PDFs
- Number of exact duplicates
- Total pages extracted
- Empty and low-text pages
- Total extracted characters
- Number of generated chunks
- A preview of the first generated chunk

## Initial Proof-of-Concept Results

The initial test was conducted using two sample legal PDFs.

| Metric | Result |
|---|---:|
| PDFs discovered | 2 |
| Unique PDFs | 2 |
| Exact duplicates | 0 |
| Total pages | 165 |
| Total extracted characters | 389,185 |
| Generated chunks | 520 |
| Empty pages | 0 |
| Low-text pages | 0 |

Both sample PDFs passed the current extraction validation checks.

These results demonstrate that the initial pipeline works on the tested documents. They do not establish extraction accuracy or performance across the full 35,000+ PDF collection.

## Current Chunking Strategy

The current chunker uses:

- Chunk size: 1,000 characters
- Overlap: 150 characters
- Page-wise chunking
- Source filename and page number retained in chunk metadata

This is an initial character-based strategy. Legal paragraph boundaries, section-aware chunking, token-based limits, and more advanced document structure handling are future improvements.

## Current Limitations

- Scanned PDFs requiring OCR are not yet handled.
- Extraction validation uses basic text-length checks; passing validation does not guarantee perfect extraction.
- SHA-256 detects byte-identical files, not near-duplicates or documents with equivalent content.
- Legal section-aware chunking is not yet implemented.
- Embedding generation and vector database integration are pending.
- Processing state tracking, retry handling, and full-corpus reconciliation are pending.

## Next Development Stages

1. Improve document normalization and extraction quality checks.
2. Implement embedding generation.
3. Integrate a vector database.
4. Store structured metadata and source references.
5. Introduce an ingestion registry for processing status and failure tracking.
6. Test the pipeline on a larger authorized legal document collection.

## Project Status

**Current stage: PDF discovery, duplicate detection, text extraction, validation, and basic chunking.**

This repository represents an evolving proof of concept for an automated legal document ingestion system.
