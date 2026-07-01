"""Canonical sample patches used across multiple test modules."""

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

PATCH_MIXED = """@@ -5,12 +5,20 @@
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

PATCH_WITH_SECRETS = """@@ -1,7 +1,9 @@
-def configure():
+def configure(api_key: str):
-    token = "old-token-value"
+    token = "ghp_AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
+    secret = "sk-AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
+    password = "hunter2"
+    api_secret = "my-secret-value"
     pass
"""
