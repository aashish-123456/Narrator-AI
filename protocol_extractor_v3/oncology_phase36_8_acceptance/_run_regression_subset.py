"""Run the existing package and export-gate tests. Does not call run_all()."""
import tests_regression as regression

NAMES = [
    name for name in dir(regression)
    if name.startswith("test_pkg_") or name.startswith("test_fill_template_")
]
failed = 0
for name in NAMES:
    fn = getattr(regression, name)
    try:
        fn()
        print("PASS", name)
    except Exception as exc:
        failed += 1
        print("FAIL", name, type(exc).__name__, exc)
print(f"{len(NAMES) - failed} passed, {failed} failed, {len(NAMES)} total")
raise SystemExit(1 if failed else 0)
