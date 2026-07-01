# Implementation Brief: GitHub Weekly Code Self-Improvement Analyzer

## 1. Goal

Build a Python script/app that authenticates with GitHub, pulls the authenticated user's recent contributions, analyzes their commits from the past week, and produces a self-improvement report focused on:

1. What the developer is currently doing well.
2. What can be improved in their coding habits and code quality.
3. Approximate engineering hours spent, with confidence and caveats.
4. Concrete, growth-oriented recommendations based on commit history, diffs, and code-quality signals.

The tool is for personal developer reflection, not performance ranking, compensation, billing, or surveillance.

## 2. Intended Consumer of This Brief

This document is written for an implementation agent. It should be detailed enough for the agent to design and build the first working version, while making unresolved assumptions explicit.

## 3. Core User Workflow

1. User authenticates with GitHub.
2. App identifies the authenticated GitHub identity.
3. User chooses an analysis scope:
   - Analyze one selected repository.
   - Analyze all repositories the user contributed to during the past week, including private repositories accessible to the token.
4. App fetches commits authored by the authenticated GitHub user within the selected time window.
5. App filters and normalizes commits.
6. App analyzes code-quality signals and estimates time spent.
7. App sends selected diff/context chunks to MiMo v2.5 through the official API using LangChain/OpenAI-compatible calls.
8. App generates a self-improvement report.

## 4. Scope and Constraints

### In Scope

- Python implementation.
- LangChain for LLM orchestration where practical.
- MiMo v2.5 official API as the LLM provider.
- GitHub personal access token authentication.
- Contributions from all repositories the authenticated user contributed to, including private repositories the token can access.
- Analysis limited to commits from the authenticated GitHub identity.
- Default analysis window: past 7 days.
- Single-repo and all-repos modes.
- Code-quality analysis focused on self-improvement.
- Approximate time-spent estimation using commit timestamps, diff size, and heuristics.

### Out of Scope for First Version

- Billing-grade time tracking.
- Manager dashboards or team ranking.
- IDE/OS telemetry collection.
- Organization-wide comparative analytics.
- Full historical analysis beyond the initial weekly window.
- Guaranteed exact ownership resolution for commits using unverified emails.

## 5. GitHub Identity and Repository Rules

Use the authenticated GitHub user as the source of truth.

Implementation should:

- Fetch the authenticated user via GitHub API.
- Match commits to that user using GitHub commit author association when available.
- Also consider commit author email/name metadata, but treat this as secondary and lower confidence.
- Include private repositories if the provided GitHub token has access.
- Include repositories where the user contributed, not only repositories owned by the user.
- Exclude commits from bots or automation unless they can be confidently attributed to the user.

Important caveat: GitHub search and repository APIs may expose contribution data differently depending on token scopes, private repo access, fork visibility, and whether commits are linked to the authenticated GitHub account.

## 6. Code-Quality Analysis Framework

Use a multi-dimensional rubric. Do not rely on a single score or raw line counts.

Recommended dimensions:

1. **Change size and batching**
   - Commits per day.
   - Files changed per commit.
   - Lines added/deleted per commit.
   - Large or risky commits, e.g. over 500 changed lines or over 10 files.

2. **Readability and maintainability**
   - Clear structure.
   - Naming quality.
   - Simplicity of changes.
   - Avoidance of unnecessary cleverness.

3. **Complexity trend**
   - Cyclomatic complexity.
   - Cognitive complexity where available.
   - Whether commits increase or reduce complexity in touched functions.
   - Recommended tool: `lizard` for multi-language support.
   - Optional Python-specific tool: `radon`.

4. **Testing behavior**
   - Whether production-code commits also touch test files.
   - New or modified tests for meaningful behavior changes.
   - Test quality as judged by the LLM from diff context.

5. **Rework and churn**
   - Files repeatedly touched in a short window.
   - Same-day fix-on-fix patterns.
   - Reverts.
   - Repeated edits to the same area within 7–14 days.

6. **Defensive coding and reliability**
   - Error handling.
   - Input validation.
   - Type narrowing or contract checks.
   - Avoidance of swallowed exceptions.
   - Useful error messages and logging.

7. **Technical debt indicators**
   - TODO/FIXME additions.
   - Debug code left behind, e.g. `print`, `console.log`, `debugger`.
   - Linter-disable additions.
   - Copy-paste duplication.
   - Generated or vendored code accidentally mixed into commits.

8. **Architecture and coupling**
   - Files that frequently change together.
   - Changes that cross too many unrelated modules.
   - Whether abstractions are clarified or made more tangled.

9. **Work rhythm and sustainability**
   - Off-hours and weekend commits.
   - Long apparent sessions.
   - Highly fragmented commit cadence.
   - Present this gently as a sustainability signal, not a moral judgment.

10. **Strengths and growth areas**
   - Always report both.
   - Phrase findings as coaching feedback.
   - Avoid ranking, shaming, or absolute claims about developer ability.

## 7. Engineering-Hours Estimation

Time estimates must be approximate and clearly labeled as such.

Use a blended heuristic:

1. **Session-based estimate**
   - Group commits into coding sessions.
   - Default max gap between commits in same session: 120 minutes.
   - Add an initial-work allowance for the first commit in a session, default 120 minutes.
   - Cap single sessions to avoid impossible results.

2. **Diff-size estimate**
   - Estimate effort from added/deleted lines and changed files.
   - Weight by file type and generated/vendor/lockfile filters.
   - Treat this as weak evidence because line count only loosely correlates with effort.

3. **Complexity/context estimate**
   - Increase estimate for complex function changes, cross-module changes, migrations, or risky refactors.
   - Decrease estimate for mechanical formatting, generated files, lockfiles, dependency bumps, or simple config changes.

4. **Reconciled estimate**
   - Combine session, diff-size, and complexity estimates.
   - Use a weighted median or bounded weighted average.
   - Include a confidence score.

Suggested initial weights:

```text
session_hours    = 0.45
diff_size_hours  = 0.25
complexity_hours = 0.30
```

If a future modeled estimator is added, such as a Standard Coder-style model trained on commit diffs, it can replace or reduce the diff-size and complexity heuristics.

### Confidence Bands

Report confidence as:

- High: >= 0.75
- Medium: 0.50–0.74
- Low: 0.25–0.49
- Very low: < 0.25

Signals that should increase confidence:

- More commits in the analysis period.
- Regular commit cadence.
- Agreement between session-based and diff-based estimates.
- Low proportion of generated/vendor/lockfile changes.
- Clear author identity match.

Signals that should reduce confidence:

- Very few commits.
- Squashed commits.
- Large gaps between commits.
- Very large commits.
- Co-authored commits.
- Multiple author emails.
- Heavy generated-code changes.
- Private/fork visibility gaps.

Always include this caveat in the report: estimated hours are for personal reflection only and are not accurate enough for billing, productivity ranking, or compensation decisions.

## 8. MiMo v2.5 API Integration

Use MiMo v2.5 through its OpenAI-compatible API.

Default recommendation:

- Model: `mimo-v2.5-pro`
- Base URL: `https://api.xiaomimimo.com/v1`
- Authentication: `MIMO_API_KEY` environment variable
- API key format expected for pay-as-you-go: `sk-...`
- Use lowercase model IDs.
- Use structured JSON output.
- Prefer thinking mode for code-review analysis if cost is acceptable.

Example LangChain setup:

```python
import os
from langchain_openai import ChatOpenAI

llm = ChatOpenAI(
    model="mimo-v2.5-pro",
    api_key=os.environ["MIMO_API_KEY"],
    base_url="https://api.xiaomimimo.com/v1",
    temperature=1.0,
    timeout=60,
    max_retries=2,
)

llm = llm.bind(
    extra_body={"thinking": {"type": "enabled"}},
    response_format={"type": "json_object"},
)
```

Implementation notes:

- Validate all LLM responses with `jsonschema` or Pydantic.
- Retry once with a stricter repair prompt if JSON validation fails.
- Cache LLM results by commit SHA and diff hash to avoid repeated cost.
- For complex multi-turn tool-calling flows, prefer the raw OpenAI SDK because LangChain may not preserve MiMo-specific reasoning fields.
- Ask the user to provide the API key at runtime; never hard-code it.

Resolved MiMo decisions for v1:

1. Use `mimo-v2.5-pro` by default.
2. Enable thinking mode by default.
3. Private/proprietary repository diffs are allowed to be sent to MiMo's hosted API.
4. No token/cost limit is required for v1.

Open MiMo decision before implementation:

1. Whether the provided key is pay-as-you-go `sk-...` or token-plan `tp-...`. Default to pay-as-you-go unless the user provides a token-plan key.

## 9. LLM Prompt Design

The prompt should be tuned for accurate, actionable self-improvement feedback.

Prompt principles:

- Use rubric-first, diff-second structure.
- Send only relevant changed functions plus minimal surrounding context when possible.
- Avoid sending entire repositories.
- Require JSON output with fixed fields.
- Use integer scales, not floating-point scores.
- Include explicit anchors for each score.
- Ask for strengths and improvements separately.
- Ask the model to cite concrete evidence from the diff.
- Forbid invented facts not present in the diff or metadata.
- Limit the number of findings per commit to avoid noisy feedback.
- Frame all feedback as personal growth coaching.

Recommended output shape per commit:

```json
{
  "summary": "string",
  "strengths": [
    {
      "title": "string",
      "evidence": "string",
      "why_it_matters": "string"
    }
  ],
  "improvements": [
    {
      "title": "string",
      "evidence": "string",
      "suggestion": "string",
      "severity": "low|medium|high"
    }
  ],
  "scores": {
    "readability": 1,
    "maintainability": 1,
    "testing": 1,
    "complexity_management": 1,
    "reliability": 1
  },
  "confidence": "low|medium|high"
}
```

Use 1–5 score anchors:

- 1 = Needs focused improvement.
- 2 = Some useful practices, but recurring issues.
- 3 = Solid baseline with specific improvement opportunities.
- 4 = Strong practice with minor refinements.
- 5 = Excellent example worth repeating.

## 10. Detailed Implementation Plan

### Phase 1: Project Setup

- Create Python project structure.
- Add dependencies:
  - `requests` or `httpx`
  - `PyGithub` or direct GitHub REST/GraphQL client
  - `GitPython`
  - `langchain`
  - `langchain-openai`
  - `pydantic`
  - `jsonschema`
  - `lizard`
  - optional: `radon`
- Load configuration from environment variables.
- Define settings for GitHub token, MiMo API key, analysis window, model, and cache path.

### Phase 2: GitHub Authentication and Repo Discovery

- Authenticate with GitHub.
- Fetch authenticated user profile.
- Discover repositories contributed to within the last week.
- Include private repositories accessible to the token.
- Allow user to select:
  - single repo mode
  - all contributed repos mode
- Store repository metadata locally for the run.

### Phase 3: Commit Collection

- For each selected repository:
  - fetch commits from the last 7 days
  - filter to commits authored by the authenticated user
  - collect SHA, parent SHA, timestamp, message, author, committer, changed files, additions, deletions, patch/diff
- Exclude or tag:
  - merge commits
  - bot commits
  - generated files
  - lockfiles
  - vendored files
  - dependency-only bumps
  - co-authored commits

### Phase 4: Static and Heuristic Analysis

- Parse diffs and file changes.
- Compute change-size metrics.
- Run `lizard` on touched files where available.
- Detect test co-change.
- Detect debug-code additions.
- Detect TODO/FIXME additions.
- Detect linter-disable additions.
- Detect rework/churn patterns across the weekly window.
- Compute initial quality dimensions and confidence values.

### Phase 5: Time Estimation

- Group commits into sessions using timestamp gaps.
- Compute session-based hours.
- Compute diff-size estimate after filtering generated and low-effort files.
- Compute complexity/context adjustment.
- Reconcile estimates.
- Apply caps and outlier rules.
- Produce total estimated hours, per-repo hours, and confidence band.

### Phase 6: LLM Analysis

- Build compact commit-analysis payloads.
- Include:
  - commit metadata
  - file summaries
  - relevant diff hunks
  - static metrics
  - rubric and JSON schema
- Call MiMo v2.5 through LangChain/OpenAI-compatible endpoint.
- Validate response.
- Retry or repair invalid JSON.
- Cache successful responses.

### Phase 7: Aggregation and Report Generation

- Aggregate per-commit findings into weekly themes.
- Identify top strengths.
- Identify top improvement areas.
- Include examples from commits.
- Include time estimate with caveats.
- Include code-quality scores with confidence.
- Generate output as Markdown first.
- Optional later output: HTML report.

### Phase 8: CLI Interface

- Provide a CLI-only flow:
  - authenticate/configure tokens
  - select analysis mode
  - run analysis
  - write report to file
- Example command:

```bash
python analyze.py --since 7d --scope all --output report.md
```

No web UI is required for v1.

### Phase 9: Validation

- Test with a small public repository first.
- Test with private repository access.
- Test commit author matching.
- Test JSON schema validation failures.
- Test generated-file filtering.
- Test all-repos mode with rate-limit handling.
- Confirm no API keys are logged.

## 11. Privacy and Safety Requirements

- Never print or store GitHub or MiMo API keys.
- Redact secrets from diffs before LLM calls.
- Allow users to exclude repositories or file paths.
- Allow dry-run mode that reports what would be sent to the LLM.
- Cache only non-sensitive metadata by default, or document cache contents clearly.
- Make hosted-LLM code sharing explicit because private repository diffs may be sent to MiMo.
  - For v1, private repository diffs are allowed to be sent to MiMo after the user configures the API key.

## 12. Report Tone Requirements

The report should sound like a personal coding coach.

Use language like:

- "You showed strength in..."
- "A useful next improvement would be..."
- "This pattern may be worth watching..."
- "Confidence is low because there were only two commits."

Avoid language like:

- "Poor performance"
- "Bad developer"
- "Productivity score"
- "Underperforming"
- "This took too long"

## 13. Resolved Product Decisions for v1

1. GitHub authentication uses a personal access token.
2. The first version is CLI-only.
3. Private repository diffs may be sent to MiMo's hosted API.
4. MiMo v2.5 thinking mode is enabled by default.
5. No budget or token limit is enforced for v1.
6. Reports are Markdown-only.
7. Historical weekly reports do not need to be stored for trend analysis.

## 14. Remaining Open Questions

Before implementation, confirm only if needed:

1. Whether the MiMo API key is pay-as-you-go `sk-...` or token-plan `tp-...`.
2. Which GitHub personal access token scopes should be documented for the user's intended private-repo access.
