"""Compatibility shim: the regression suite moved to ``tests/tests_regression.py``.

Several non-test callers (e.g. ``qa_qualify.py`` and a couple of one-off
acceptance scripts) import this module by bare name with
``import tests_regression``. Rather than edit those callers during the folder
restructure, this shim loads the relocated module under this same name and
rebinds it in ``sys.modules`` so ``import tests_regression`` keeps returning the
real module object.
"""

import importlib.util as _ilu
import os as _os
import sys as _sys

_REAL = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "tests", "tests_regression.py")
_spec = _ilu.spec_from_file_location(__name__, _REAL)
_mod = _ilu.module_from_spec(_spec)
_sys.modules[__name__] = _mod
_spec.loader.exec_module(_mod)
