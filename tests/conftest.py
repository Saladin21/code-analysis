"""Shared fixtures and helpers for deterministic-core tests."""

from __future__ import annotations

import json
import shutil
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest


# ---------------------------------------------------------------------------
# Fixture paths
# ---------------------------------------------------------------------------

FIXTURES = Path(__file__).parent / "fixtures"

# ── .env isolation ────────────────────────────────────────────────────
# pydantic-settings 2.14 reads the .env file with higher priority than
# init kwargs, so the only reliable isolation is to move it aside during
# the test session and restore it afterwards.

_ENV_PATH = Path(__file__).resolve().parent.parent / ".env"
_ENV_BACKUP_PATH = _ENV_PATH.with_suffix(".env.test-backup")


def pytest_sessionstart(session: pytest.Session) -> None:
    if _ENV_PATH.exists():
        shutil.move(str(_ENV_PATH), str(_ENV_BACKUP_PATH))


def pytest_sessionfinish(session: pytest.Session) -> None:
    if _ENV_BACKUP_PATH.exists():
        shutil.move(str(_ENV_BACKUP_PATH), str(_ENV_PATH))


# ---------------------------------------------------------------------------
# Sample GitHub patch / diff strings
# ---------------------------------------------------------------------------

PYTHON_SIMPLE_PATCH = """@@ -1,5 +1,7 @@
 def greet(name: str) -> str:
-    return "Hello, " + name
+    if not name:
+        return "Hello, world!"
+    return f"Hello, {name}"

 def add(a: int, b: int) -> int:
     return a + b
"""

PYTHON_ADDITION_PATCH = """@@ -0,0 +1,10 @@
+from __future__ import annotations
+
+
+def new_function(x: int, y: int) -> int:
+    \"\"\"Compute the sum of two integers.\"\"\"
+    return x + y
+
+
+class NewClass:
+    pass
"""

PYTHON_DELETION_PATCH = """@@ -10,15 +10,8 @@
 def old_function():
     print("deprecated")
-
-
-def unused_helper():
-    return None
-
-
-def also_unused():
-    return 42
 """

PATCH_WITH_DEBUG = """@@ -20,7 +20,8 @@
 def process_data(items: list) -> dict:
     result = {}
     for item in items:
+        print(f"DEBUG: processing {item}")
+        import pdb; pdb.set_trace()
         result[item.id] = item.value
     return result
"""

PATCH_WITH_TODO = """@@ -50,6 +50,9 @@
 def calculate_discount(price: float, rate: float) -> float:
     if rate < 0:
         raise ValueError("Rate must be non-negative")
+    # TODO: handle bulk discount tiers
+    # FIXME: This formula does not account for tax
+    # TODO: add caching for frequently queried prices
     return price * (1 - rate)
"""

PATCH_WITH_LINTER_DISABLE = """@@ -100,10 +100,12 @@
 from typing import Any
 
 
+# type: ignore
 # pylint: disable=unused-import
 import unused_module  # noqa
 # eslint-disable-next-line
 def some_complex_function():
+    # ts-ignore
     pass
 """

PATCH_WHITESPACE_ONLY = """@@ -1,7 +1,7 @@
 def spaced_out():
-    x = 1
-    y = 2
+    x = 1  
+    y = 2  
     z = 3
     return x + y + z
"""

PATCH_MIXED_FILE = """@@ -5,12 +5,20 @@
 def process(items):
     results = []
     for item in items:
+        print(f"processing {item}")
         results.append(item * 2)
     return results
 
 
+def helper():
+    pass
+
+
 def cleanup():
-    # TODO: implement cleanup
-    pass
+    # FIXME: cleanup still not implemented
+    # pylint: disable=fixme
+    raise NotImplementedError
+
+# type: ignore
 """


# ---------------------------------------------------------------------------
# Sample commit data
# ---------------------------------------------------------------------------

def sample_commits(
    base_time: datetime | None = None,
    gap_minutes: list[int] | None = None,
    count: int = 5,
) -> list[dict[str, Any]]:
    """Build a synthetic commit list with configurable gaps.

    Parameters
    ----------
    base_time : datetime, optional
        Reference start (utc). Defaults to now - 1 day.
    gap_minutes : list[int], optional
        Minutes between consecutive commits.  Default ``[15]*count``.
    count : int
        Number of commits to produce.

    Returns
    -------
    list[dict]
        Each dict has keys matching ``CommitRecord`` fields.
    """
    if base_time is None:
        base_time = datetime.now(timezone.utc) - timedelta(days=1)
    if gap_minutes is None:
        gap_minutes = [15] * count

    commits: list[dict[str, Any]] = []
    current = base_time
    for i in range(count):
        gap = gap_minutes[i] if i < len(gap_minutes) else 15
        current = current + timedelta(minutes=gap)
        commits.append(
            {
                "repo_full_name": "owner/repo",
                "sha": f"a{i:040d}",
                "parent_shas": [f"a{i:040d}"],
                "message": f"Commit {i}: implement feature",
                "author_name": "Test User",
                "author_email": "test@example.com",
                "github_author_login": "testuser",
                "committed_at": current,
                "files": [
                    {
                        "filename": "src/main.py",
                        "status": "modified",
                        "additions": 10,
                        "deletions": 2,
                        "changes": 12,
                        "patch": PYTHON_SIMPLE_PATCH,
                    }
                ],
                "is_merge": False,
                "is_coauthored": False,
                "identity_confidence": 1.0,
            }
        )
    return commits


# ---------------------------------------------------------------------------
# Sample classification / tag results
# ---------------------------------------------------------------------------

SAMPLE_CLASSIFICATIONS: dict[str, str] = {
    "src/main.py": "source",
    "src/utils/helpers.py": "source",
    "tests/test_main.py": "test",
    "tests/integration/test_api.py": "test",
    "requirements-dev.txt": "config",
    "docs/README.md": "documentation",
    "node_modules/lodash/index.js": "vendor",
    "dist/bundle.min.js": "generated",
    "package-lock.json": "lockfile",
    "yarn.lock": "lockfile",
    ".github/workflows/ci.yml": "config",
    "Dockerfile": "config",
    "src/generated/api_pb2.py": "generated",
    "vendor/requests/adapters.py": "vendor",
    "spec/test_helper.exs": "test",
    "coverage/lcov.info": "generated",
    "Cargo.lock": "lockfile",
    "poetry.lock": "lockfile",
    "Pipfile.lock": "lockfile",
    "pnpm-lock.yaml": "lockfile",
    "README.md": "documentation",
    "docs/guide/usage.md": "documentation",
    "src/__generated__/types.ts": "generated",
    "third_party/mozilla/parser.py": "vendor",
    "tests/unit/test_service.py": "test",
    "_build/html/index.html": "generated",
}


# ---------------------------------------------------------------------------
# Helper: flatten sessions into commit count
# ---------------------------------------------------------------------------

def session_commit_counts(
    sessions: list[list[Any]],
) -> list[int]:
    """Return the number of commits per session."""
    return [len(s) for s in sessions]


# ---------------------------------------------------------------------------
# pytest markers / configurables
# ---------------------------------------------------------------------------

def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--run-slow",
        action="store_true",
        default=False,
        help="Run slow integration-level tests",
    )


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line("markers", "slow: mark test as slow")


def pytest_collection_modifyitems(
    config: pytest.Config, items: list[pytest.Item]
) -> None:
    if config.getoption("--run-slow"):
        return
    skip_slow = pytest.mark.skip(reason="use --run-slow to enable")
    for item in items:
        if "slow" in item.keywords:
            item.add_marker(skip_slow)
