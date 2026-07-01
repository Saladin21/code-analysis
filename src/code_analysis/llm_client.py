"""MiMo / LangChain client for commit analysis with thinking mode."""

from __future__ import annotations

import json
import logging
from typing import Any

import jsonschema
from langchain_openai import ChatOpenAI

from code_analysis.cache import load as cache_load, store as cache_store
from code_analysis.config import Settings
from code_analysis.diff_parser import redact_secrets
from code_analysis.prompts import PROMPT_VERSION, build_commit_analysis_payload
from code_analysis.schemas import CommitAnalysis, CommitScores, Finding

logger = logging.getLogger(__name__)

# ── Schema for validation ────────────────────────────────────────────

_RESPONSE_SCHEMA = {
    "type": "object",
    "required": ["summary", "scores", "confidence"],
    "properties": {
        "summary": {"type": "string"},
        "strengths": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["title", "evidence"],
                "properties": {
                    "title": {"type": "string"},
                    "evidence": {"type": "string"},
                    "why_it_matters": {"type": "string"},
                },
            },
        },
        "improvements": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["title", "evidence", "suggestion", "severity"],
                "properties": {
                    "title": {"type": "string"},
                    "evidence": {"type": "string"},
                    "suggestion": {"type": "string"},
                    "severity": {"type": "string", "enum": ["low", "medium", "high"]},
                },
            },
        },
        "scores": {
            "type": "object",
            "required": ["readability", "maintainability", "testing", "complexity_management", "reliability"],
            "properties": {
                "readability": {"type": "integer", "minimum": 1, "maximum": 5},
                "maintainability": {"type": "integer", "minimum": 1, "maximum": 5},
                "testing": {"type": "integer", "minimum": 1, "maximum": 5},
                "complexity_management": {"type": "integer", "minimum": 1, "maximum": 5},
                "reliability": {"type": "integer", "minimum": 1, "maximum": 5},
            },
        },
        "confidence": {"type": "string", "enum": ["low", "medium", "high"]},
    },
}


class LLMClient:
    """Client for MiMo v2.5 commit analysis via LangChain."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._llm: ChatOpenAI | None = None

    def _get_llm(self) -> ChatOpenAI:
        """Lazy-init the LangChain chat model."""
        if self._llm is None:
            llm = ChatOpenAI(
                model=self._settings.mimo_model,
                api_key=self._settings.mimo_api_key,
                base_url=self._settings.mimo_base_url,
                temperature=1.0,
                timeout=60,
                max_retries=2,
            )
            if self._settings.thinking_enabled:
                llm = llm.bind(
                    extra_body={"thinking": {"type": "enabled"}},
                    response_format={"type": "json_object"},
                )
            else:
                llm = llm.bind(response_format={"type": "json_object"})
            self._llm = llm
        return self._llm

    def analyze_commit(
        self,
        repo_full_name: str,
        commit_sha: str,
        message: str,
        author_name: str | None,
        committed_at: str,
        file_summaries: list[dict],
        diff_excerpts: list[str],
        static_metrics: dict | None = None,
    ) -> CommitAnalysis:
        """Run LLM analysis on a single commit, with caching and validation."""
        # Build the diff text for cache key
        diff_text = "|".join(
            sorted(
                redact_secrets(d)[:500] for d in diff_excerpts if d
            )
        )

        # Check cache
        cached = cache_load(repo_full_name, commit_sha, diff_text, PROMPT_VERSION)
        if cached is not None:
            logger.info("Cache hit for %s @ %s", repo_full_name, commit_sha)
            return self._parse_response(cached, raw_response=json.dumps(cached))

        # Build messages
        messages = build_commit_analysis_payload(
            commit_sha=commit_sha,
            repo_full_name=repo_full_name,
            message=message,
            author_name=author_name,
            committed_at=committed_at,
            file_summaries=file_summaries,
            diff_excerpts=diff_excerpts,
            static_metrics=static_metrics,
        )

        # Ensure secrets redacted in messages
        for msg in messages:
            if isinstance(msg.get("content"), str):
                msg["content"] = redact_secrets(msg["content"])

        logger.info(
            "Calling MiMo for %s @ %s (%d files, %d diffs)",
            repo_full_name,
            commit_sha,
            len(file_summaries),
            len(diff_excerpts),
        )

        try:
            llm = self._get_llm()
            response = llm.invoke(messages)
            raw = response.content if hasattr(response, "content") else str(response)

            # Parse JSON from response
            parsed = self._parse_json_response(raw)

            # Validate
            jsonschema.validate(parsed, _RESPONSE_SCHEMA)

            # Cache
            cache_store(
                repo_full_name, commit_sha, diff_text, PROMPT_VERSION, parsed, self._settings.mimo_model
            )

            return self._parse_response(parsed, raw_response=raw)

        except Exception as exc:
            logger.warning(
                "MiMo analysis failed for %s @ %s: %s",
                repo_full_name,
                commit_sha,
                exc,
            )
            # Return a fallback analysis
            return CommitAnalysis(
                summary="LLM analysis unavailable for this commit.",
                confidence="low",
            )

    # ── Helpers ──────────────────────────────────────────────────────

    @staticmethod
    def _parse_json_response(raw: str) -> dict:
        """Parse JSON from LLM response, stripping markdown fences if needed."""
        text = raw.strip()
        # Remove markdown code fences if present
        if text.startswith("```"):
            # Find first and last ```
            start = text.find("\n")
            if start != -1:
                text = text[start:]
            end = text.rfind("```")
            if end != -1:
                text = text[:end]
            text = text.strip()
        return json.loads(text)

    @staticmethod
    def _parse_response(
        data: dict, raw_response: str | None = None
    ) -> CommitAnalysis:
        """Convert validated dict to CommitAnalysis model."""
        scores_data = data.get("scores", {})
        scores = CommitScores(
            readability=scores_data.get("readability", 3),
            maintainability=scores_data.get("maintainability", 3),
            testing=scores_data.get("testing", 3),
            complexity_management=scores_data.get("complexity_management", 3),
            reliability=scores_data.get("reliability", 3),
        )

        strengths = [
            Finding(
                title=s.get("title", ""),
                evidence=s.get("evidence", ""),
                why_it_matters=s.get("why_it_matters"),
            )
            for s in data.get("strengths", [])
        ]

        improvements = [
            Finding(
                title=i.get("title", ""),
                evidence=i.get("evidence", ""),
                suggestion=i.get("suggestion"),
                severity=i.get("severity", "low"),
            )
            for i in data.get("improvements", [])
        ]

        return CommitAnalysis(
            summary=data.get("summary", ""),
            strengths=strengths,
            improvements=improvements,
            scores=scores,
            confidence=data.get("confidence", "low"),
            raw_response=raw_response,
        )
