import re
from pathlib import Path
from typing import Any, Optional

import chromadb
from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from langchain_text_splitters import (
    MarkdownHeaderTextSplitter,
    RecursiveCharacterTextSplitter,
)
from openai import OpenAI

from config import CHROMA_DIR, EMBEDDING_MODEL, KB_DIR, LLM_API_KEY, LLM_BASE_URL

COLLECTION_NAME = "enterprise_kb"

DEFAULT_DOC_META = {
    "access_scope": "public",
    "min_clearance": 1,
    "allowed_roles": "customer, support_admin",
    "doc_label": "公开文档",
}


class DashScopeEmbeddings(Embeddings):
    """OpenAI-compatible Embeddings client tailored for DashScope text-embedding-v4.

    DashScope accepts up to 10 strings per batch, so we chunk requests to <= 10.
    """

    def __init__(
        self,
        api_key: str = LLM_API_KEY,
        base_url: str = LLM_BASE_URL,
        model: str = EMBEDDING_MODEL,
        batch_size: int = 10,
    ) -> None:
        self.client = OpenAI(api_key=api_key, base_url=base_url)
        self.model = model
        self.batch_size = batch_size

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for i in range(0, len(texts), self.batch_size):
            batch = [t.strip() or " " for t in texts[i : i + self.batch_size]]
            resp = self.client.embeddings.create(model=self.model, input=batch)
            ordered = sorted(resp.data, key=lambda item: item.index)
            vectors.extend([item.embedding for item in ordered])
        return vectors

    def embed_query(self, text: str) -> list[float]:
        resp = self.client.embeddings.create(
            model=self.model, input=[text.strip() or " "]
        )
        return resp.data[0].embedding


_chroma_client: chromadb.PersistentClient | None = None
_embeddings: DashScopeEmbeddings | None = None


def _get_client() -> chromadb.PersistentClient:
    global _chroma_client
    if _chroma_client is None:
        _chroma_client = chromadb.PersistentClient(path=str(CHROMA_DIR))
    return _chroma_client


def _get_embeddings() -> DashScopeEmbeddings:
    global _embeddings
    if _embeddings is None:
        _embeddings = DashScopeEmbeddings()
    return _embeddings


def get_vectorstore() -> Chroma:
    return Chroma(
        client=_get_client(),
        collection_name=COLLECTION_NAME,
        embedding_function=_get_embeddings(),
    )


def parse_markdown_with_metadata(raw_text: str) -> tuple[dict[str, Any], str]:
    """Parse optional YAML frontmatter (`--- ... ---`) permission metadata from a Markdown doc."""
    meta = dict(DEFAULT_DOC_META)
    body = raw_text

    match = re.match(r"^\s*---\s*\r?\n(.*?)\r?\n---\s*\r?\n?(.*)$", raw_text, re.DOTALL)
    if match:
        header_block, body = match.group(1), match.group(2)
        for line in header_block.splitlines():
            if ":" not in line:
                continue
            key, val = line.split(":", 1)
            k = key.strip()
            v = val.strip().strip('"').strip("'")
            if k == "min_clearance":
                try:
                    meta[k] = int(v)
                except ValueError:
                    meta[k] = 1
            elif k in ("access_scope", "allowed_roles", "doc_label"):
                meta[k] = v

    return meta, body


def _extract_doc_title(md_text: str, fallback: str) -> str:
    for line in md_text.splitlines():
        s = line.strip()
        if s.startswith("# "):
            return s[2:].strip()
    return fallback


def _split_markdown_file(md_path: Path) -> tuple[list[Document], dict[str, Any]]:
    raw_text = md_path.read_text(encoding="utf-8")
    perm_meta, body_text = parse_markdown_with_metadata(raw_text)
    doc_title = _extract_doc_title(body_text, md_path.stem)

    header_splitter = MarkdownHeaderTextSplitter(
        headers_to_split_on=[
            ("#", "h1"),
            ("##", "h2"),
            ("###", "h3"),
        ],
        strip_headers=False,
    )
    header_docs = header_splitter.split_text(body_text)

    char_splitter = RecursiveCharacterTextSplitter(
        chunk_size=550,
        chunk_overlap=90,
        separators=["\n\n", "\n", "。", "；", " ", ""],
    )

    chunks: list[Document] = []
    for idx, doc in enumerate(header_docs):
        section_parts = [
            doc.metadata.get("h2", ""),
            doc.metadata.get("h3", ""),
        ]
        section = " > ".join([p for p in section_parts if p]) or doc_title
        sub_chunks = char_splitter.split_text(doc.page_content)
        for sub_idx, text in enumerate(sub_chunks):
            enriched = f"【文档：{doc_title} | 章节：{section}】\n{text}"
            chunks.append(
                Document(
                    page_content=enriched,
                    metadata={
                        "source": md_path.name,
                        "title": doc_title,
                        "section": section,
                        "chunk_id": f"{md_path.stem}-{idx}-{sub_idx}",
                        # RBAC metadata stored natively in Chroma for pre-filtering
                        "access_scope": perm_meta["access_scope"],
                        "min_clearance": int(perm_meta["min_clearance"]),
                        "allowed_roles": perm_meta["allowed_roles"],
                        "doc_label": perm_meta["doc_label"],
                    },
                )
            )
    return chunks, perm_meta


def rebuild_index() -> dict[str, Any]:
    """Rebuild the local Chroma vector index from all .md files in knowledge_base/."""
    client = _get_client()
    existing = [c.name for c in client.list_collections()]
    if COLLECTION_NAME in existing:
        client.delete_collection(COLLECTION_NAME)

    md_files = sorted(KB_DIR.glob("*.md"))
    all_chunks: list[Document] = []
    file_stats: list[dict[str, Any]] = []

    for md_path in md_files:
        doc_chunks, perm_meta = _split_markdown_file(md_path)
        all_chunks.extend(doc_chunks)
        raw_text = md_path.read_text(encoding="utf-8")
        _, body = parse_markdown_with_metadata(raw_text)
        file_stats.append(
            {
                "filename": md_path.name,
                "title": _extract_doc_title(body, md_path.stem),
                "chunks": len(doc_chunks),
                **perm_meta,
            }
        )

    if all_chunks:
        vs = get_vectorstore()
        vs.add_documents(all_chunks)

    return {
        "doc_count": len(md_files),
        "chunk_count": len(all_chunks),
        "files": file_stats,
    }


def _collection_has_rbac_metadata() -> bool:
    client = _get_client()
    existing = [c.name for c in client.list_collections()]
    if COLLECTION_NAME not in existing:
        return False
    col = client.get_collection(COLLECTION_NAME)
    if col.count() == 0:
        return False
    sample = col.peek(limit=1)
    metas = sample.get("metadatas") or []
    return bool(metas and "access_scope" in (metas[0] or {}))


def get_index_stats() -> dict[str, Any]:
    client = _get_client()
    existing = [c.name for c in client.list_collections()]
    chunk_count = 0
    if COLLECTION_NAME in existing:
        chunk_count = client.get_collection(COLLECTION_NAME).count()
    md_files = sorted(KB_DIR.glob("*.md"))
    return {
        "doc_count": len(md_files),
        "chunk_count": chunk_count,
        "chroma_path": str(CHROMA_DIR),
        "rbac_metadata_indexed": _collection_has_rbac_metadata(),
    }


def ensure_indexed() -> dict[str, Any]:
    stats = get_index_stats()
    if stats["doc_count"] > 0 and (
        stats["chunk_count"] == 0 or not stats["rbac_metadata_indexed"]
    ):
        return rebuild_index()
    return stats


def _build_chroma_rbac_filter(user: dict[str, Any]) -> dict[str, Any]:
    scopes = list(user.get("allowed_doc_scopes") or ["public"])
    clearance = int(user.get("clearance_level", 1))
    return {
        "$and": [
            {"access_scope": {"$in": scopes}},
            {"min_clearance": {"$lte": clearance}},
        ]
    }


def retrieve(
    query: str,
    k: int = 4,
    user: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Retrieve chunks from Chroma with native RBAC metadata pre-filtering.

    When `user` is supplied, unauthorized documents are filtered out directly inside
    Chroma's `where` clause so restricted content never enters LLM context.
    """
    ensure_indexed()
    vs = get_vectorstore()

    where_filter: Optional[dict[str, Any]] = None
    if user is not None:
        where_filter = _build_chroma_rbac_filter(user)

    results = vs.similarity_search_with_relevance_scores(
        query, k=k, filter=where_filter
    )

    items: list[dict[str, Any]] = []
    for doc, score in results:
        # Defense-in-depth post-check on role metadata
        if user is not None:
            allowed_roles_str = str(doc.metadata.get("allowed_roles", "")).strip()
            if allowed_roles_str:
                allowed_set = {
                    r.strip() for r in allowed_roles_str.split(",") if r.strip()
                }
                if allowed_set and user.get("role") not in allowed_set:
                    continue

        items.append(
            {
                "source": doc.metadata.get("source", "unknown.md"),
                "title": doc.metadata.get("title", "知识库文档"),
                "section": doc.metadata.get("section", ""),
                "access_scope": doc.metadata.get("access_scope", "public"),
                "min_clearance": int(doc.metadata.get("min_clearance", 1)),
                "doc_label": doc.metadata.get("doc_label", "公开文档"),
                "content": doc.page_content,
                "score": round(float(score), 4),
            }
        )

    # Check if restricted documents matched higher than allowed results (without leaking any text!)
    restricted_hit_filtered = False
    if user is not None and int(user.get("clearance_level", 1)) < 3:
        try:
            restricted_probe = vs.similarity_search_with_relevance_scores(
                query,
                k=1,
                filter={"min_clearance": {"$gt": int(user.get("clearance_level", 1))}},
            )
            if restricted_probe:
                top_restricted_score = float(restricted_probe[0][1])
                top_allowed_score = float(items[0]["score"]) if items else -1.0
                if top_restricted_score > max(0.35, top_allowed_score):
                    restricted_hit_filtered = True
        except Exception:
            pass

    return {
        "hits": items,
        "rbac_filter": where_filter,
        "restricted_hit_filtered": restricted_hit_filtered,
    }
