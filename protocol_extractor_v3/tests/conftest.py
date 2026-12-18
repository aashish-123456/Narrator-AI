"""Pytest path setup for the relocated test suite.

The tests moved from ``protocol_extractor_v2/`` into ``protocol_extractor_v2/tests/``
during the folder restructure. They import production modules by bare name
(``import csr_export``) and occasionally sibling test modules by bare name
(``import tests_regression``). This conftest keeps both working without editing
any test file: it puts the project root (for production modules) and this tests
directory (for sibling test modules) on ``sys.path`` before collection.
"""

import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_PROJECT_ROOT = os.path.dirname(_HERE)

for _p in (_PROJECT_ROOT, _HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)
