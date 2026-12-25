"""Two chunking strategies for controlled RAG A/B evaluation:

Strategy A (Baseline): Fixed-length character chunking without Markdown header awareness
                       and without injecting document/section context prefixes.
Strategy B (Treatment): Markdown header-hierarchy chunking (`#`, `##`, `###`) with
                        recursive paragraph splitting and explicit `【文档 | 章节】`
                        context preservation on every chunk.
"""

from pathlib import Path
from typing import Any

from langchain_core.documents import Document
from langchain_text_splitters import (
    CharacterTextSplitter,
    MarkdownHeaderTextSplitter,
    RecursiveCharacterTextSplitter,
)

from agent.rag import parse_markdown_with_metadata


def _extract_title(body_text: str, fallback: str) -> str:
    for line in body_text.splitlines():
        s = line.strip()
        if s.startswith("# "):
            return s[2:].strip()
    return fallback


def chunk_fixed_length(
    md_files: list[Path],
    chunk_size: int = 300,
    chunk_overlap: int = 40,
) -> tuple[list[Document], dict[str, Any]]:
    """Strategy A: Fixed-length chunking (naive baseline).

    Splits raw Markdown body strictly by character length without respecting
    Markdown headings or table boundaries, and without prepending section titles.
    """
    splitter = CharacterTextSplitter(
        separator="",
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        keep_separator=True,
    )

    chunks: list[Document] = []
    broken_tables = 0
    for md_path in md_files:
        raw = md_path.read_text(encoding="utf-8")
        perm_meta, body = parse_markdown_with_metadata(raw)
        title = _extract_title(body, md_path.stem)
        parts = splitter.split_text(body.strip())
        for idx, text in enumerate(parts):
            # Detect broken Markdown table (has pipe rows `| ... |` without header separator `| :---` or vice versa)
            has_pipe_row = "| " in text or " |" in text
            has_table_sep = ":---" in text or "---:" in text
            if has_pipe_row and not has_table_sep:
                broken_tables += 1
            chunks.append(
                Document(
                    page_content=text,
                    metadata={
                        "source": md_path.name,
                        "title": title,
                        "section": "",  # Fixed-length chunker has no structural section awareness
                        "strategy": "fixed_length",
                        "chunk_id": f"fixed-{md_path.stem}-{idx}",
                        "access_scope": perm_meta["access_scope"],
                        "min_clearance": int(perm_meta["min_clearance"]),
                    },
                )
            )

    lengths = [len(c.page_content) for c in chunks] or [0]
    stats = {
        "strategy": "fixed_length",
        "label": "策略 A：固定长度切分 (chunk_size=300, overlap=40)",
        "chunk_count": len(chunks),
        "avg_chunk_len": round(sum(lengths) / len(lengths), 1),
        "min_chunk_len": min(lengths),
        "max_chunk_len": max(lengths),
        "orphan_table_chunks": broken_tables,
    }
    return chunks, stats


def chunk_markdown_header(
    md_files: list[Path],
    chunk_size: int = 320,
    chunk_overlap: int = 50,
) -> tuple[list[Document], dict[str, Any]]:
    """Strategy B: Markdown header-hierarchy chunking with section context injection.

    Splits by `#`, `##`, `###` headers first, then applies recursive semantic splitting
    only when a section exceeds `chunk_size`, while prepending `【文档：... | 章节：...】`
    so every chunk retains complete hierarchical context.
    """
    header_splitter = MarkdownHeaderTextSplitter(
        headers_to_split_on=[
            ("#", "h1"),
            ("##", "h2"),
            ("###", "h3"),
        ],
        strip_headers=False,
    )
    char_splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        separators=["\n\n", "\n", "。", "；", " ", ""],
    )

    chunks: list[Document] = []
    broken_tables = 0
    for md_path in md_files:
        raw = md_path.read_text(encoding="utf-8")
        perm_meta, body = parse_markdown_with_metadata(raw)
        title = _extract_title(body, md_path.stem)
        header_docs = header_splitter.split_text(body)

        for idx, doc in enumerate(header_docs):
            section_parts = [
                doc.metadata.get("h2", ""),
                doc.metadata.get("h3", ""),
            ]
            section = " > ".join([p for p in section_parts if p]) or title
            content = doc.page_content.strip()
            # Keep compact Markdown tables intact if the whole section is reasonably sized
            if "| :---" in content and len(content) <= 700:
                sub_chunks = [content]
            else:
                sub_chunks = char_splitter.split_text(content)

            for sub_idx, text in enumerate(sub_chunks):
                enriched = f"【文档：{title} | 章节：{section}】\n{text}"
                has_pipe_row = "| " in text or " |" in text
                has_table_sep = ":---" in text or "---:" in text
                if has_pipe_row and not has_table_sep:
                    broken_tables += 1
                chunks.append(
                    Document(
                        page_content=enriched,
                        metadata={
                            "source": md_path.name,
                            "title": title,
                            "section": section,
                            "strategy": "markdown_header",
                            "chunk_id": f"md-{md_path.stem}-{idx}-{sub_idx}",
                            "access_scope": perm_meta["access_scope"],
                            "min_clearance": int(perm_meta["min_clearance"]),
                        },
                    )
                )

    lengths = [len(c.page_content) for c in chunks] or [0]
    stats = {
        "strategy": "markdown_header",
        "label": "策略 B：Markdown 标题层级切分（保留章节上下文）",
        "chunk_count": len(chunks),
        "avg_chunk_len": round(sum(lengths) / len(lengths), 1),
        "min_chunk_len": min(lengths),
        "max_chunk_len": max(lengths),
        "orphan_table_chunks": broken_tables,
    }
    return chunks, stats
