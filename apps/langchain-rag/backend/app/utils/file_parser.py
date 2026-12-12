"""File parser utility - extract text from various file formats."""
from pathlib import Path


def parse_file(file_path: str | Path) -> str:
    """Extract text content from a file based on its extension.

    Supported: .txt, .md, .pdf, .docx, .xlsx, .csv, .json
    """
    path = Path(file_path)
    ext = path.suffix.lower()

    parsers = {
        ".txt": _parse_txt,
        ".md": _parse_txt,
        ".csv": _parse_csv,
        ".json": _parse_json,
        ".pdf": _parse_pdf,
        ".docx": _parse_docx,
        ".xlsx": _parse_xlsx,
    }

    parser = parsers.get(ext)
    if not parser:
        raise ValueError(f"不支持的文件类型: {ext}")

    return parser(path)


def _parse_txt(path: Path) -> str:
    """Parse plain text or markdown files."""
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def _parse_csv(path: Path) -> str:
    """Parse CSV into readable text format."""
    import csv
    lines = []
    with open(path, "r", encoding="utf-8-sig") as f:
        reader = csv.reader(f)
        headers = next(reader, None)
        if headers:
            lines.append(" | ".join(headers))
            lines.append("-" * 50)
        for row in reader:
            lines.append(" | ".join(row))
    return "\n".join(lines)


def _parse_json(path: Path) -> str:
    """Parse JSON into readable text format."""
    import json
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)

    # Handle list of objects
    if isinstance(data, list):
        lines = []
        for i, item in enumerate(data):
            if isinstance(item, dict):
                lines.append(f"--- 记录 {i + 1} ---")
                lines.append(json.dumps(item, ensure_ascii=False, indent=2))
        return "\n\n".join(lines) if lines else json.dumps(data, ensure_ascii=False, indent=2)

    return json.dumps(data, ensure_ascii=False, indent=2)


def _parse_pdf(path: Path) -> str:
    """Parse PDF using PyPDF2 (fallback to pdfplumber)."""
    try:
        from PyPDF2 import PdfReader
        reader = PdfReader(str(path))
        text_parts = []
        for page in reader.pages:
            page_text = page.extract_text()
            if page_text:
                text_parts.append(page_text)
        result = "\n\n".join(text_parts)
        if result.strip():
            return result
    except Exception:
        pass

    # Fallback to pdfplumber
    import pdfplumber
    text_parts = []
    with pdfplumber.open(str(path)) as pdf:
        for page in pdf.pages:
            page_text = page.extract_text()
            if page_text:
                text_parts.append(page_text)
    return "\n\n".join(text_parts)


def _parse_docx(path: Path) -> str:
    """Parse Word (.docx) document."""
    from docx import Document
    doc = Document(str(path))
    paragraphs = [p.text for p in doc.paragraphs if p.text.strip()]
    return "\n\n".join(paragraphs)


def _parse_xlsx(path: Path) -> str:
    """Parse Excel (.xlsx) spreadsheet."""
    from openpyxl import load_workbook
    wb = load_workbook(str(path), read_only=True)
    all_text = []
    for sheet_name in wb.sheetnames:
        ws = wb[sheet_name]
        all_text.append(f"--- 工作表: {sheet_name} ---")
        for row in ws.iter_rows(values_only=True):
            row_text = " | ".join(str(cell) if cell is not None else "" for cell in row)
            if row_text.strip():
                all_text.append(row_text)
    return "\n".join(all_text)
