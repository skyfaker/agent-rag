from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from ..observability import logger


@dataclass(frozen=True)
class ParsedPage:
    text: str
    page: int | None


class DocumentParser(Protocol):
    name: str
    version: str

    def supports(self, filename: str, mime_type: str | None = None) -> bool:
        ...

    def parse(self, data: bytes) -> list[ParsedPage]:
        ...


class PdfParser:
    name = "liteparse-pdf"
    version = "2.14.2-with-pypdf-fallback"

    def supports(self, filename: str, mime_type: str | None = None) -> bool:
        return Path(filename).suffix.lower() == ".pdf" or mime_type == "application/pdf"

    def parse(self, data: bytes) -> list[ParsedPage]:
        if looks_like_html(data):
            logger.warning("[pdf parser] [invalid_payload] reason=html_content")
            raise ValueError("文件内容不是 PDF，而是 HTML 页面；请检查下载地址或上传内容")
        try:
            parsed = _liteparse_extract(data)
            if parsed:
                return [ParsedPage(text=item["text"], page=item.get("page")) for item in parsed]
        except Exception:
            # LiteParse may require native dependencies that are unavailable in
            # a minimal local environment, so keep pypdf as a PDF-only fallback.
            pass
        from pypdf import PdfReader

        reader = PdfReader(__import__("io").BytesIO(data))
        return [ParsedPage(text=page.extract_text() or "", page=index + 1) for index, page in enumerate(reader.pages)]


class ParserRegistry:
    def __init__(self, parsers: list[DocumentParser] | None = None) -> None:
        self.parsers = parsers or [PdfParser()]

    def register(self, parser: DocumentParser) -> None:
        self.parsers.insert(0, parser)

    def resolve(self, filename: str, mime_type: str | None = None) -> DocumentParser:
        for parser in self.parsers:
            if parser.supports(filename, mime_type):
                return parser
        raise ValueError(f"暂不支持的文件格式：{filename}")


parser_registry = ParserRegistry()


def looks_like_html(data: bytes) -> bool:
    """Detect common HTML error/login pages uploaded with a .pdf suffix."""
    sample = data[:1024].lstrip(b" \t\r\n\x00\\")
    lowered = sample.lower()
    return lowered.startswith((b"<!doctype html", b"<html", b"<?xml"))


def _liteparse_extract(data: bytes) -> list[dict] | None:
    from liteparse import LiteParse

    ocr_enabled = os.getenv("LITEPARSE_OCR_ENABLED", "false").lower() == "true"
    result = LiteParse(output_format="markdown", ocr_enabled=ocr_enabled).parse(data)
    pages: list[dict] = []
    for page in getattr(result, "pages", []):
        # LiteParse already rendered the page as Markdown. Reading this field
        # preserves headings, lists, tables, links, and other structure that
        # would be lost by rebuilding text from text_items.
        text = str(getattr(page, "markdown", "") or "").strip()
        if text:
            pages.append({"text": text, "page": getattr(page, "page_num", None)})
    if pages:
        return pages
    text = str(getattr(result, "text", "") or "")
    return [{"text": text, "page": None}] if text else None


def extract_text(filename: str, data: bytes) -> list[dict]:
    return [{"text": page.text, "page": page.page} for page in parser_registry.resolve(filename).parse(data)]


def split_text(text: str, chunk_size: int = 1200, overlap: int = 160) -> list[str]:
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if not text:
        return []
    try:
        from llama_index.core.node_parser import SentenceSplitter

        return SentenceSplitter(chunk_size=chunk_size, chunk_overlap=overlap).split_text(text)
    except Exception:
        chunks: list[str] = []
        start = 0
        while start < len(text):
            end = min(len(text), start + chunk_size)
            chunks.append(text[start:end])
            if end == len(text):
                break
            start = max(0, end - overlap)
        return chunks
