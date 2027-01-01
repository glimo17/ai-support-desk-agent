"""REST client for the independent RAG Vectorial knowledge service."""

import logging
import re
from typing import Any

import httpx

from agent.config import settings

logger = logging.getLogger(__name__)


class RAGClientError(Exception):
    """The knowledge service could not answer the search request."""


class RAGClient:
    def __init__(self) -> None:
        self.client = httpx.AsyncClient(
            base_url=settings.rag_base_url.rstrip("/"),
            timeout=settings.rag_request_timeout,
            headers={"X-Api-Key": settings.rag_api_key},
        )

    async def search(self, query: str) -> list[dict[str, Any]]:
        try:
            response = await self.client.post(
                "/api/v1/search",
                json={
                    "query": query,
                    "top_k": settings.rag_top_k,
                    "similarity_threshold": settings.rag_similarity_threshold,
                },
            )
            response.raise_for_status()
            results = response.json().get("results", [])
            if not isinstance(results, list):
                raise ValueError("results is not a list")
            logger.info("RAG search returned %s chunk(s)", len(results))
            return results
        except (httpx.HTTPError, ValueError, TypeError) as error:
            status = getattr(getattr(error, "response", None), "status_code", None)
            logger.error("RAG search failed: %s status=%s", type(error).__name__, status)
            raise RAGClientError("The project knowledge service is unavailable.") from None

    async def close(self) -> None:
        await self.client.aclose()


def expand_query(query: str) -> str:
    """Add stable ecosystem vocabulary when the user's language is too broad."""
    if re.search(r"\b(arquitectura|architecture|componentes|components|flujo|flow)\b", query, re.IGNORECASE):
        return (
            query
            + "\nAI Support Desk system architecture components React frontend C# API "
            "Python Agent MCP Server PostgreSQL Docker communication flow"
        )
    return query


def strip_untrusted_links(answer: str) -> str:
    """A small local model may fabricate URLs; citations must remain source labels only."""
    return re.sub(r"\[([^\]]+)\]\(https?://[^)]+\)", r"\1", answer)


def format_context(results: list[dict[str, Any]]) -> str:
    """Compact, source-labelled context for the model."""
    sections = []
    for index, result in enumerate(results, start=1):
        repository = result.get("repository") or result.get("source") or "unknown"
        title = result.get("title") or "Untitled"
        heading = " > ".join(result.get("heading_path") or [])
        label = f"{repository} — {title}" + (f" — {heading}" if heading else "")
        sections.append(f"[Source {index}: {label}]\n{str(result.get('text', ''))[:900]}")
    return "\n\n".join(sections)


rag_client = RAGClient()
