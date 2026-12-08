
import hashlib


def calculate_file_hash(file_path):
    """
    Calculate SHA-256 hash without loading the entire PDF into memory.
    """
    sha256 = hashlib.sha256()

    with open(file_path, "rb") as file:
        for block in iter(lambda: file.read(1024 * 1024), b""):
            sha256.update(block)

    return sha256.hexdigest()


def find_duplicates(pdf_files):
    """
    Group PDF files by their SHA-256 hash.
    """
    hash_groups = {}

    for pdf_path in pdf_files:
        file_hash = calculate_file_hash(pdf_path)

        if file_hash not in hash_groups:
            hash_groups[file_hash] = []

        hash_groups[file_hash].append(pdf_path)

    unique_files = []
    duplicates = []

    for file_hash, files in hash_groups.items():
        unique_files.append(files[0])

        if len(files) > 1:
            duplicates.extend(files[1:])

    return unique_files, duplicates
