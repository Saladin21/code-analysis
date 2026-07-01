# Detailed Implementation Plan: GitHub Weekly Code Self-Improvement Analyzer

## 1. Product Summary

Build a CLI-only Python tool that uses a GitHub personal access token to analyze the authenticated user's commits from the past week across either one selected repository or all repositories they contributed to, including private repositories the token can access.

The output is a Markdown self-improvement report that explains:

- What the developer did well.
- What they can improve.
- Approximate engineering hours spent.
- Confidence and caveats for each major conclusion.
- Concrete next actions for growth.

The tool uses deterministic Git/diff/static-analysis signals plus MiMo v2.5 Pro through its OpenAI-compatible API with thinking mode enabled.

## 2. Final v1 Decisions

| Area | Decision |
|---|---|
| Interface | CLI only |
| GitHub auth | Personal access token |
| GitHub scope | All contributed repos or one selected repo |
| Private repos | Included if token has access |
| LLM provider | MiMo v2.5 official API |
| Default model | `mimo-v2.5-pro` |
| Thinking mode | Enabled by default |
| Report format | Markdown only |
| Budget/token limit | No limit for v1 |
| Historical reports | Not stored for trend analysis |
| Privacy | Private diffs may be sent to MiMo hosted API |

## 3. Recommended Repository Structure

```text
code-analysis/
  brief.md
  implementation-plan.md
  pyproject.toml
  README.md
  .env.example
  src/
    code_analysis/
      __init__.py
      cli.py
      config.py
      github_client.py
      repo_discovery.py
      commit_collector.py
      diff_parser.py
      filters.py
      static_metrics.py
      time_estimator.py
      llm_client.py
      prompts.py
      schemas.py
      aggregator.py
      report_writer.py
      cache.py
      logging_config.py
  tests/
    test_filters.py
    test_time_estimator.py
    test_diff_parser.py
    test_schemas.py
    fixtures/
```

## 4. Dependencies

### Required

```text
python >= 3.11
typer
rich
python-dotenv
httpx
PyGithub
GitPython
langchain
langchain-openai
pydantic
jsonschema
lizard
```

### Optional Later

```text
radon          # Python-specific maintainability/complexity metrics
tenacity       # More advanced retries if LangChain defaults are not enough
pytest-cov     # Coverage during development
```

## 5. Environment Configuration

Use environment variables and `.env` support for local development.

`.env.example`:

```bash
GITHUB_TOKEN=ghp_xxx
MIMO_API_KEY=sk_xxx
MIMO_BASE_URL=https://api.xiaomimimo.com/v1
MIMO_MODEL=mimo-v2.5-pro
```

Recommended GitHub token scopes:

- Public-only use: `public_repo` or fine-grained read access to selected public repositories.
- Private repo use: `repo` for classic PAT, or fine-grained read access to target private repositories.
- Required permissions should include repository metadata and contents read access.

Never log tokens.

## 6. CLI Design

Use `typer` for a clean CLI.

### Primary Command

```bash
python -m code_analysis.cli analyze --since 7d --scope all --output report.md
```

### Options

```text
--since TEXT              Default: 7d. Initial supported values: 7d or ISO date.
--scope [all|repo]        Default: all.
--repo TEXT               Required when --scope repo. Format: owner/name.
--output PATH             Default: code-analysis-report.md.
--dry-run                 Show repositories/commits and estimated LLM payloads without calling MiMo.
--include-private/--no-include-private
                          Default: include private repos accessible to token.
--max-gap-minutes INT     Default: 120. Session grouping threshold.
--first-commit-minutes INT
                          Default: 120. Initial work allowance for each session.
--verbose                 Enable detailed logs without secrets.
```

### Example Commands

```bash
# Analyze all contributed repositories from the last week
python -m code_analysis.cli analyze --scope all --since 7d --output weekly-report.md

# Analyze one repository
python -m code_analysis.cli analyze --scope repo --repo octocat/example --since 7d

# Preview what will be analyzed without sending diffs to MiMo
python -m code_analysis.cli analyze --scope all --dry-run
```

## 7. Data Flow

```text
CLI args/env
  -> config validation
  -> GitHub authenticated user lookup
  -> repository discovery
  -> commit collection
  -> commit filtering/normalization
  -> diff parsing
  -> static metrics
  -> time estimation
  -> LLM commit analysis
  -> aggregation
  -> Markdown report
```

## 8. Implementation Phases

## Phase 1: Project Bootstrap

### Tasks

1. Create Python package structure.
2. Add `pyproject.toml` with dependencies and console script entrypoint.
3. Add `.env.example`.
4. Add basic logging config.
5. Add config loader.

### Acceptance Criteria

- `python -m code_analysis.cli --help` works.
- Missing `GITHUB_TOKEN` or `MIMO_API_KEY` produces a clear error.
- No secrets appear in logs or tracebacks.

## Phase 2: Configuration Module

### File

`src/code_analysis/config.py`

### Responsibilities

- Load environment variables.
- Parse CLI options.
- Normalize analysis window.
- Validate MiMo model/base URL.
- Store session estimator defaults.

### Suggested Model

```python
from pydantic import BaseModel, Field

class Settings(BaseModel):
    github_token: str
    mimo_api_key: str
    mimo_base_url: str = "https://api.xiaomimimo.com/v1"
    mimo_model: str = "mimo-v2.5-pro"
    thinking_enabled: bool = True
    max_gap_minutes: int = 120
    first_commit_minutes: int = 120
```

### Acceptance Criteria

- Settings can be loaded from env.
- CLI values override defaults.
- Token values are redacted in debug output.

## Phase 3: GitHub Client

### File

`src/code_analysis/github_client.py`

### Responsibilities

- Create authenticated GitHub client.
- Fetch authenticated user.
- Fetch repositories accessible to the token.
- Fetch commits and commit details.
- Handle rate limits and API errors gracefully.

### Implementation Notes

- Use `PyGithub` for initial implementation.
- If repository contribution discovery is limited, combine:
  - authenticated user's repositories,
  - organization repositories visible to token,
  - GitHub search API for commits authored by user since date.
- Prefer GitHub-linked author identity when available.

### Acceptance Criteria

- Authenticated username is printed in verbose mode.
- Invalid token produces actionable error.
- Private repo access works when the token has permission.

## Phase 4: Repository Discovery

### File

`src/code_analysis/repo_discovery.py`

### Responsibilities

- Discover repositories with commits from the authenticated user during the analysis window.
- Support explicit `owner/name` repository mode.
- Deduplicate repositories.
- Mark repo visibility: public/private.

### Strategy

For v1, implement two modes:

1. **Explicit repo mode**
   - Fetch the repository by full name.
   - Validate token access.

2. **All contributed repos mode**
   - Query repositories accessible to the token.
   - For each repo, request commits since the analysis start date.
   - Keep repositories where at least one commit matches the authenticated user.

This may be slower but is simpler and reliable for v1.

### Acceptance Criteria

- `--scope repo --repo owner/name` analyzes only that repo.
- `--scope all` returns all accessible repos with matching commits.
- Repos without matching user commits are skipped.

## Phase 5: Commit Collection

### File

`src/code_analysis/commit_collector.py`

### Commit Data Model

```python
class ChangedFile(BaseModel):
    filename: str
    status: str
    additions: int
    deletions: int
    changes: int
    patch: str | None = None

class CommitRecord(BaseModel):
    repo_full_name: str
    sha: str
    parent_shas: list[str]
    message: str
    author_name: str | None
    author_email: str | None
    github_author_login: str | None
    committed_at: datetime
    files: list[ChangedFile]
    is_merge: bool
    is_coauthored: bool
    identity_confidence: float
```

### Responsibilities

- Fetch commit details including file patches.
- Keep only commits matching authenticated GitHub identity.
- Tag co-authored commits.
- Tag merge commits.
- Preserve enough metadata for report evidence.

### Identity Matching Rules

High confidence:

- GitHub API commit author login equals authenticated user login.

Medium confidence:

- Commit email is associated with authenticated user if available.

Low confidence:

- Author name/email resembles user but GitHub does not link it.

For v1, include high and medium confidence commits by default; include low confidence only if explicitly enabled later.

### Acceptance Criteria

- Commit records serialize cleanly.
- Merge commits are tagged.
- Co-authored commits are detected from commit message trailers.

## Phase 6: Filtering and Normalization

### File

`src/code_analysis/filters.py`

### Filters/Tags

Do not necessarily discard every filtered item. Prefer tagging so the report can explain confidence.

Tag files as:

- `generated`
- `vendor`
- `lockfile`
- `test`
- `documentation`
- `config`
- `source`

Initial path rules:

```text
Lockfiles: package-lock.json, yarn.lock, pnpm-lock.yaml, poetry.lock, Pipfile.lock, Cargo.lock
Vendor: vendor/, third_party/, node_modules/
Generated: dist/, build/, coverage/, *.min.js, generated/, __generated__/
Tests: test/, tests/, spec/, __tests__/, *_test.*, *.test.*, *.spec.*
Docs: docs/, README*, *.md
```

### Acceptance Criteria

- Filtering is deterministic and unit tested.
- Generated/vendor/lockfile changes are excluded from effort-heavy metrics.
- Test files are recognized for test co-change calculation.

## Phase 7: Diff Parsing

### File

`src/code_analysis/diff_parser.py`

### Responsibilities

- Parse GitHub patch strings.
- Count added/deleted lines excluding whitespace-only changes where possible.
- Detect added debug statements.
- Detect added TODO/FIXME.
- Detect added linter disables.
- Extract compact hunks for LLM input.

### Detection Rules

Debug additions:

```text
print(
console.log(
debugger;
pdb.set_trace
breakpoint()
```

Linter disable additions:

```text
eslint-disable
ts-ignore
type: ignore
noqa
pylint: disable
```

### Acceptance Criteria

- Added/deleted line counts match fixture patches.
- Diff hunks can be truncated safely for LLM payloads.
- Secret-like values are redacted before LLM payload creation.

## Phase 8: Static Metrics

### File

`src/code_analysis/static_metrics.py`

### Responsibilities

- Run `lizard` on checked-out/touched source files where possible.
- Collect cyclomatic complexity, function length, parameter count, and warnings.
- Compute per-commit summaries from touched files.

### Practical v1 Approach

Use repository checkout through `GitPython` only when static metrics are needed.

Workflow:

1. Clone or open repository in a local cache directory.
2. Checkout target commit.
3. Run `lizard` on touched source files.
4. Optionally checkout parent commit and compare complexity.

If checkout or parent comparison fails, continue with available diff-only metrics and lower confidence.

### Acceptance Criteria

- `lizard` metrics are captured for supported files.
- Static-analysis failures do not crash the whole run.
- Missing metrics are represented as `None` with lower confidence.

## Phase 9: Time Estimation

### File

`src/code_analysis/time_estimator.py`

### Inputs

- Commit timestamps.
- Additions/deletions.
- File categories.
- Complexity/static metrics.
- Commit tags: merge, generated-heavy, co-authored.

### Algorithm

#### 1. Session-Based Estimate

1. Sort commits by timestamp.
2. Group consecutive commits into sessions when gap <= `max_gap_minutes`.
3. Each session duration:
   - `(last_commit_time - first_commit_time) + first_commit_minutes`.
4. Cap single session at 12 hours.
5. Cap single commit contribution at 8 hours.

#### 2. Diff-Size Estimate

1. Exclude generated/vendor/lockfile lines from primary effort.
2. Compute effective changed lines:

```text
effective_lines = source_added + source_deleted * 0.6 + test_changed * 0.5 + config_changed * 0.4 + docs_changed * 0.25
```

3. Convert lines to hours using a conservative range:

```text
small/simple:     80-120 effective lines/hour
normal feature:   40-80 effective lines/hour
complex/risky:    15-40 effective lines/hour
```

4. Pick the band based on complexity, file spread, and commit message/type.

#### 3. Complexity/Context Adjustment

Increase effort estimate when:

- Many modules are touched.
- Complexity increases or high-complexity functions are edited.
- Commit appears to be a refactor/migration.
- Commit has high test/code coupling.

Decrease effort estimate when:

- Generated/lockfile-heavy.
- Formatting-only.
- Documentation-only.
- Dependency-bump-only.

#### 4. Reconciliation

Initial v1 formula:

```text
final_hours = weighted_median_or_average(
  session_hours * 0.45,
  diff_size_hours * 0.25,
  complexity_hours * 0.30
)
```

### Confidence Score

Compute 0–1 confidence from:

```text
sample_size          0.20
session_regularity   0.20
estimator_agreement  0.30
identity_confidence  0.15
outlier_rate         0.15
```

### Acceptance Criteria

- Unit tests cover session grouping.
- Unit tests cover caps.
- Unit tests cover generated-file exclusion.
- Output includes hours and confidence band.

## Phase 10: MiMo/LangChain Client

### File

`src/code_analysis/llm_client.py`

### Responsibilities

- Configure `ChatOpenAI` with MiMo base URL.
- Enable thinking mode.
- Request JSON output.
- Validate responses.
- Retry once on invalid JSON.
- Cache successful responses by commit SHA + diff hash.

### Client Setup

```python
from langchain_openai import ChatOpenAI

llm = ChatOpenAI(
    model=settings.mimo_model,
    api_key=settings.mimo_api_key,
    base_url=settings.mimo_base_url,
    temperature=1.0,
    timeout=60,
    max_retries=2,
)

llm = llm.bind(
    extra_body={"thinking": {"type": "enabled"}},
    response_format={"type": "json_object"},
)
```

### Acceptance Criteria

- One simple prompt returns valid JSON.
- Invalid JSON response path is tested with a mock.
- API key is never printed.

## Phase 11: Prompt and Schema Design

### Files

- `src/code_analysis/prompts.py`
- `src/code_analysis/schemas.py`

### Prompt Requirements

The prompt must:

- Be rubric-first.
- Include commit metadata.
- Include compact diff hunks.
- Include static metrics.
- Ask for strengths and improvements.
- Require evidence for each finding.
- Forbid claims not supported by provided data.
- Use a growth-oriented tone.
- Output strict JSON.

### Suggested Per-Commit Schema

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

### Score Anchors

```text
1 = Needs focused improvement.
2 = Some useful practices, but recurring issues.
3 = Solid baseline with specific improvement opportunities.
4 = Strong practice with minor refinements.
5 = Excellent example worth repeating.
```

### Acceptance Criteria

- Schema validation rejects missing required fields.
- Prompt can be rendered from fixture commit data.
- Prompt does not include secrets after redaction.

## Phase 12: Cache

### File

`src/code_analysis/cache.py`

### Responsibilities

- Avoid repeated MiMo calls for same commit/diff.
- Store cache locally.
- Keep implementation simple for v1.

### Cache Key

```text
sha256(repo_full_name + commit_sha + normalized_diff_hash + prompt_version)
```

### Cache Contents

- LLM JSON response.
- Prompt version.
- Timestamp.
- Model name.

Do not store API keys. Document that cache may contain analysis derived from private code.

### Acceptance Criteria

- Same commit/diff reuses cached result.
- Prompt-version change invalidates cache.

## Phase 13: Aggregation

### File

`src/code_analysis/aggregator.py`

### Responsibilities

- Combine commit-level static metrics and LLM findings.
- Identify weekly themes.
- Deduplicate repeated improvement suggestions.
- Select representative examples.
- Compute summary scores and confidence.

### Aggregation Rules

- Prefer recurring patterns over one-off issues.
- Weight high-confidence commits more heavily.
- Do not let large generated commits dominate.
- Always include at least one strength when data exists.
- If data is sparse, say so clearly.

### Output Model

```python
class WeeklyReportData(BaseModel):
    username: str
    since: datetime
    until: datetime
    repos_analyzed: list[str]
    commits_analyzed: int
    estimated_hours: float
    estimated_hours_confidence: str
    top_strengths: list[Theme]
    top_improvements: list[Theme]
    quality_summary: QualitySummary
    caveats: list[str]
```

### Acceptance Criteria

- Aggregator handles zero commits.
- Aggregator handles LLM failures gracefully.
- Repeated findings are grouped into themes.

## Phase 14: Markdown Report Writer

### File

`src/code_analysis/report_writer.py`

### Report Structure

```markdown
# Weekly Code Self-Improvement Report

## Summary

## Scope Analyzed

## Estimated Engineering Time

## What You Did Well

## Improvement Opportunities

## Code Quality Signals

## Testing and Reliability Signals

## Work Rhythm Signals

## Representative Commits

## Confidence and Caveats

## Suggested Focus for Next Week
```

### Tone Rules

- Coaching, not judgmental.
- Never rank the developer.
- Never call the estimate a productivity score.
- Use confidence language.
- Use concrete examples.

### Acceptance Criteria

- Report is valid Markdown.
- Report includes time estimate caveat.
- Report includes privacy/hosted-LLM note when MiMo was used.
- Report is useful even with sparse data.

## Phase 15: Dry-Run Mode

### Behavior

When `--dry-run` is set:

- Authenticate with GitHub.
- Discover repos.
- Collect commits.
- Show counts and files that would be analyzed.
- Show approximate token/payload size if available.
- Do not call MiMo.
- Do not write LLM cache.

### Acceptance Criteria

- Dry-run works without `MIMO_API_KEY` if no LLM call is made.
- Dry-run clearly shows what private repos/diffs would be sent.

## Phase 16: Error Handling

### Expected Errors

| Error | User-Facing Message |
|---|---|
| Missing GitHub token | `Set GITHUB_TOKEN or pass it through your environment.` |
| Invalid GitHub token | `GitHub authentication failed. Check token and repo permissions.` |
| Rate limit | `GitHub rate limit reached. Retry after <time>.` |
| Missing MiMo key | `Set MIMO_API_KEY or run with --dry-run.` |
| MiMo API failure | `MiMo analysis failed for some commits; report uses available static signals.` |
| No commits found | `No matching commits found for this user and time window.` |
| Repo inaccessible | `Repository not found or token lacks access: owner/name.` |

### Acceptance Criteria

- Partial failures do not destroy the whole report unless core auth fails.
- Error messages include next action.
- Stack traces are hidden unless `--verbose` is enabled.

## Phase 17: Testing Plan

### Unit Tests

- Config loading.
- Token redaction.
- File classification filters.
- Co-author detection.
- Merge commit tagging.
- Diff parsing.
- Debug/TODO/linter-disable detection.
- Session grouping.
- Time-estimate caps.
- Confidence-band mapping.
- JSON schema validation.
- Report rendering with sparse data.

### Integration Tests

- GitHub client with mocked API responses.
- MiMo client with mocked OpenAI-compatible responses.
- End-to-end dry-run with fixture commits.
- End-to-end report generation from fixture data.

### Manual Tests

1. Analyze a small public repo.
2. Analyze a private repo with known commits.
3. Run all-repos mode on a token with multiple private repos.
4. Run dry-run mode and verify no MiMo call is made.
5. Force invalid MiMo JSON and verify retry/fallback.

## Phase 18: Security and Privacy Checklist

- [ ] No tokens logged.
- [ ] No tokens written to cache.
- [ ] Secret-like values redacted from diffs before LLM calls.
- [ ] Dry-run mode shows what would leave the machine.
- [ ] Cache contents documented.
- [ ] Private repo transmission to MiMo stated clearly in report or CLI confirmation.
- [ ] `.env` is gitignored.

## Phase 19: v1 Milestones

### Milestone 1: CLI Skeleton

- Config loading.
- CLI options.
- Auth validation.

Deliverable: `--help` and config validation work.

### Milestone 2: GitHub Data Collection

- Repo discovery.
- Commit collection.
- Identity matching.

Deliverable: dry-run lists repos, commits, files changed.

### Milestone 3: Deterministic Analysis

- Filters.
- Diff parsing.
- Static metrics.
- Time estimation.

Deliverable: report can be generated without LLM.

### Milestone 4: MiMo Analysis

- LangChain MiMo client.
- Prompt/schema.
- JSON validation.
- Cache.

Deliverable: per-commit LLM findings are produced and cached.

### Milestone 5: Final Report

- Aggregation.
- Markdown writer.
- Caveats and confidence.

Deliverable: complete Markdown weekly self-improvement report.

### Milestone 6: Hardening

- Tests.
- Error handling.
- Rate-limit handling.
- Privacy checklist.

Deliverable: reliable v1 ready for personal use.

## 20. Future Enhancements After v1

- OAuth/device-flow auth.
- HTML report.
- Historical trend storage.
- Standard Coder-style learned time estimator.
- Local/self-hosted model option for private code.
- Better changed-function extraction using language parsers.
- GitHub GraphQL optimization for contribution discovery.
- Pull request context analysis.
- IDE telemetry integration for more accurate time estimates.
