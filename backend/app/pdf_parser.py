"""Multi-PDF ingestion and deterministic character-offset text extraction via pypdf."""

from __future__ import annotations

import io
import re
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

from pypdf import PdfReader

from backend.app.models import DocumentItem, DocumentPacket, ParsedDocument


def normalize_extracted_text(raw: str) -> str:
    """Normalize line endings and collapse excess whitespace deterministically."""
    text = raw.replace("\r\n", "\n").replace("\r", "\n")
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.split("\n")]
    normalized_lines: List[str] = []
    blank_run = 0
    for line in lines:
        if not line:
            blank_run += 1
            if blank_run <= 1:
                normalized_lines.append("")
        else:
            blank_run = 0
            normalized_lines.append(line)
    return "\n".join(normalized_lines).strip()


def infer_doc_type(filename: str) -> str:
    lower = filename.lower()
    if "msa" in lower or "master" in lower or "contract" in lower or "baa" in lower:
        return "MSA"
    if "dpa" in lower or "addendum" in lower:
        return "DPA"
    if "sla" in lower:
        return "SLA"
    if "runbook" in lower or "dr" in lower:
        return "Runbook"
    if "policy" in lower or "ssp" in lower:
        return "Policy"
    return "SOP"


def extract_pdf_bytes(
    pdf_bytes: bytes,
    filename: str,
    *,
    doc_id: str | None = None,
) -> ParsedDocument:
    """Parse a single PDF byte stream into normalized text with deterministic character offsets."""
    reader = PdfReader(io.BytesIO(pdf_bytes))
    page_texts: List[str] = []
    page_offsets: List[Dict[str, int]] = []
    cursor = 0

    for page_idx, page in enumerate(reader.pages, start=1):
        raw_page = page.extract_text() or ""
        clean_page = normalize_extracted_text(raw_page)
        if page_texts and clean_page:
            cursor += 2  # "\n\n" separator between non-empty pages
        start_char = cursor
        end_char = start_char + len(clean_page)
        page_offsets.append(
            {
                "page": page_idx,
                "start_char": start_char,
                "end_char": end_char,
            }
        )
        if clean_page:
            page_texts.append(clean_page)
            cursor = end_char

    full_text = "\n\n".join(page_texts).strip()
    if not full_text:
        raise ValueError(f"PDF '{filename}' contains no extractable text")

    stem = re.sub(r"[^a-zA-Z0-9_-]+", "-", Path(filename).stem).strip("-").lower() or "document"
    resolved_doc_id = doc_id or f"doc-{stem}"
    return ParsedDocument(
        doc_id=resolved_doc_id,
        filename=filename,
        title=Path(filename).stem.replace("_", " ").replace("-", " ").strip() or filename,
        doc_type=infer_doc_type(filename),  # type: ignore[arg-type]
        page_count=max(1, len(reader.pages)),
        char_count=len(full_text),
        text=full_text,
        page_offsets=page_offsets,
    )


def parse_uploaded_pdfs(
    files: Sequence[Tuple[str, bytes]],
    *,
    min_files: int = 2,
    max_files: int = 5,
) -> List[ParsedDocument]:
    """Validate and parse 2-5 uploaded company PDFs into normalized ParsedDocuments."""
    if len(files) < min_files or len(files) > max_files:
        raise ValueError(
            f"Upload between {min_files} and {max_files} PDF documents (received {len(files)})."
        )

    parsed: List[ParsedDocument] = []
    seen_ids: Dict[str, int] = {}
    for idx, (filename, raw_bytes) in enumerate(files, start=1):
        if not raw_bytes:
            raise ValueError(f"Uploaded file '{filename}' is empty.")
        lower = filename.lower()
        if lower.endswith(".pdf") or raw_bytes[:4] == b"%PDF":
            doc = extract_pdf_bytes(raw_bytes, filename)
        elif lower.endswith((".txt", ".md")):
            text = normalize_extracted_text(raw_bytes.decode("utf-8", errors="replace"))
            if not text:
                raise ValueError(f"Uploaded text file '{filename}' is empty.")
            stem = re.sub(r"[^a-zA-Z0-9_-]+", "-", Path(filename).stem).strip("-").lower() or f"doc-{idx}"
            doc = ParsedDocument(
                doc_id=f"doc-{stem}",
                filename=filename,
                title=Path(filename).stem.replace("_", " ").replace("-", " ").strip() or filename,
                doc_type=infer_doc_type(filename),  # type: ignore[arg-type]
                page_count=max(1, (len(text) // 1800) + 1),
                char_count=len(text),
                text=text,
                page_offsets=[{"page": 1, "start_char": 0, "end_char": len(text)}],
            )
        else:
            raise ValueError(f"Unsupported file '{filename}'. Please upload PDF documents (.pdf).")

        base_id = doc.doc_id
        count = seen_ids.get(base_id, 0) + 1
        seen_ids[base_id] = count
        if count > 1:
            doc = doc.model_copy(update={"doc_id": f"{base_id}-{count}"})
        parsed.append(doc)
    return parsed


def packet_to_parsed_documents(packet: DocumentPacket) -> List[ParsedDocument]:
    """Convert a stored DocumentPacket into ParsedDocument records with deterministic offsets."""
    docs: List[ParsedDocument] = []
    for item in packet.documents:
        docs.append(
            ParsedDocument(
                doc_id=item.doc_id,
                filename=f"{item.doc_id}.pdf",
                title=item.title,
                doc_type=item.doc_type,
                page_count=item.page_count,
                char_count=len(item.content),
                text=item.content,
                page_offsets=[{"page": 1, "start_char": 0, "end_char": len(item.content)}],
            )
        )
    return docs


def parsed_documents_to_packet(
    packet_id: str,
    title: str,
    docs: List[ParsedDocument],
    *,
    domain: str = "Uploaded Multi-PDF Packet",
) -> DocumentPacket:
    """Convert ParsedDocuments into a DocumentPacket for MCP & workflow execution."""
    items = [
        DocumentItem(
            doc_id=d.doc_id,
            title=d.title or d.filename,
            doc_type=d.doc_type,
            version="1.0",
            page_count=d.page_count,
            content=d.text,
        )
        for d in docs
    ]
    return DocumentPacket(
        packet_id=packet_id,
        title=title,
        domain=domain,
        description=f"Parsed {len(docs)} uploaded documents ({sum(d.page_count for d in docs)} pages).",
        total_pages=sum(d.page_count for d in docs),
        documents=items,
    )
