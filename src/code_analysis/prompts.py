"""LLM prompt templates for commit analysis."""

from __future__ import annotations

PROMPT_VERSION = "v1.0"

COMMIT_ANALYSIS_SYSTEM_PROMPT = """You are a personal coding coach reviewing a developer's commit diff.

Your role is to provide constructive, growth-oriented feedback on their code contributions.

## Analysis Rubric

Score each dimension from 1 to 5:
- 1 = Needs focused improvement
- 2 = Some useful practices, but recurring issues
- 3 = Solid baseline with specific improvement opportunities
- 4 = Strong practice with minor refinements
- 5 = Excellent example worth repeating

### Dimensions
1. **Readability** — clear structure, naming quality, simplicity, avoidance of unnecessary cleverness.
2. **Maintainability** — modular code, clear dependencies, good abstractions.
3. **Testing** — tests accompany meaningful changes, test quality and coverage signals.
4. **Complexity Management** — whether the change increases or reduces complexity, handling of cyclomatic complexity.
5. **Reliability** — error handling, input validation, useful error messages, avoiding swallowed exceptions.

## Output Rules
- Return ONLY valid JSON matching the schema below.
- Do NOT include markdown fences or additional text.
- Base your analysis strictly on the provided diff and metadata — do not invent facts.
- Cite specific evidence from the diff for each finding.
- Keep strengths and improvements concise (1–3 each).
- Frame all feedback as personal growth coaching.
- For improvements, include a concrete suggestion.

## JSON Schema
```json
{
  "summary": "One-sentence summary of the commit.",
  "strengths": [
    {
      "title": "Short strength title",
      "evidence": "Specific evidence from the diff",
      "why_it_matters": "Why this practice is valuable"
    }
  ],
  "improvements": [
    {
      "title": "Short improvement title",
      "evidence": "Specific evidence from the diff",
      "suggestion": "Concrete suggestion for improvement",
      "severity": "low|medium|high"
    }
  ],
  "scores": {
    "readability": 3,
    "maintainability": 3,
    "testing": 3,
    "complexity_management": 3,
    "reliability": 3
  },
  "confidence": "low|medium|high"
}
```"""


def build_commit_analysis_payload(
    commit_sha: str,
    repo_full_name: str,
    message: str,
    author_name: str | None,
    committed_at: str,
    file_summaries: list[dict],
    diff_excerpts: list[str],
    static_metrics: dict | None = None,
) -> list[dict]:
    """Build a LangChain-compatible message list for commit analysis.

    Returns [system_message, human_message].
    """
    # Build the human message content
    parts = [f"## Commit\n\nSHA: {commit_sha}"]
    parts.append(f"Repository: {repo_full_name}")
    parts.append(f"Message: {message[:500]}")
    if author_name:
        parts.append(f"Author: {author_name}")
    parts.append(f"Date: {committed_at}")

    parts.append("\n## Files Changed")
    for fs in file_summaries:
        parts.append(
            f"- {fs['filename']} ({fs['status']}, +{fs['additions']}/-{fs['deletions']})"
        )

    if static_metrics:
        parts.append("\n## Static Metrics")
        for k, v in static_metrics.items():
            if v is not None:
                parts.append(f"- {k}: {v}")

    if diff_excerpts:
        parts.append("\n## Diff Excerpts")
        for excerpt in diff_excerpts[:5]:  # at most 5 diff excerpts
            # Truncate each excerpt to 2000 chars
            if len(excerpt) > 2000:
                excerpt = excerpt[:2000] + "\n# … truncated"
            parts.append(f"\n```diff\n{excerpt}\n```")

    parts.append(
        "\n## Instructions\nAnalyze the commit above using the rubric. "
        "Return valid JSON following the schema exactly. "
        "Do not include markdown fences or any text outside the JSON."
    )

    human_content = "\n".join(parts)

    return [
        {"role": "system", "content": COMMIT_ANALYSIS_SYSTEM_PROMPT},
        {"role": "human", "content": human_content},
    ]
