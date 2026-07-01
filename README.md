# Code Analysis — Weekly Self-Improvement Report

A CLI tool that analyzes your GitHub commits from the past week and generates a
personalised Markdown self-improvement report.

## Quick Start

```bash
# Install
pip install .

# Set up tokens
cp .env.example .env
# Edit .env with your GITHUB_TOKEN and MIMO_API_KEY

# Run
python -m code_analysis.cli analyze --scope all --since 7d --output report.md
```

## CLI Options

| Option | Default | Description |
|---|---|---|
| `--since` | `7d` | Analysis window (`7d` or ISO date) |
| `--scope` | `all` | `all` or `repo` |
| `--repo` | — | Required when `--scope repo`, format `owner/name` |
| `--output` | `code-analysis-report.md` | Output report path |
| `--dry-run` | — | Preview without calling MiMo |
| `--include-private` / `--no-include-private` | include | Include private repos |
| `--max-gap-minutes` | 120 | Session grouping threshold |
| `--first-commit-minutes` | 120 | Initial work allowance per session |
| `--verbose` | — | Detailed logs (no secrets) |

## Report Sections

- Summary & scope
- Estimated engineering time (approximate, for reflection only)
- What you did well
- Improvement opportunities
- Code quality signals
- Testing and reliability signals
- Work rhythm signals
- Representative commits
- Confidence and caveats
- Suggested focus for next week

## Privacy

- API keys are never logged or stored in cache.
- Private repository diffs **may be sent** to MiMo's hosted API when you
  provide an API key.
- Use `--dry-run` to see exactly what would be sent.
- Cache files contain analysis results derived from your code; treat them
  accordingly.
