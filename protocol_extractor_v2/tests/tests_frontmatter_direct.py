"""Run the plain-function frontmatter assertions when pytest is unavailable."""
from __future__ import annotations

import importlib
import sys
import types


def main() -> int:
    # tests_frontmatter imports pytest only for its optional __main__ entry point.
    sys.modules.setdefault("pytest", types.ModuleType("pytest"))
    module = importlib.import_module("tests_frontmatter")
    tests = [
        (name, value)
        for name, value in vars(module).items()
        if name.startswith("test_") and callable(value)
    ]
    passed = 0
    for name, test in tests:
        try:
            test()
        except Exception as exc:
            print(f"FAIL {name} {type(exc).__name__}: {exc}")
            return 1
        print(f"PASS {name}")
        passed += 1
    print(f"{passed} passed, 0 failed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
