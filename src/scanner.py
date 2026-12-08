
from pathlib import Path


def scan_pdfs(folder_path):
    """
    Recursively discover all PDF files in the given folder.
    """
    folder = Path(folder_path)

    if not folder.exists():
        raise FileNotFoundError(f"Folder not found: {folder}")

    pdf_files = list(folder.rglob("*.pdf"))

    return sorted(pdf_files)
