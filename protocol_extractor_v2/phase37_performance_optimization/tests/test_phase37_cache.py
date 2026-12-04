"""Phase 37 cache correctness (foundation)."""
from __future__ import annotations

import tempfile
from pathlib import Path

import os
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from phase37_performance_optimization import phase37_cache as cache  # noqa: E402


def test_identical_input_reuses():
    with tempfile.TemporaryDirectory() as td:
        os.environ["CSR_PHASE37_CACHE_DB"] = str(Path(td) / "t.sqlite3")
        key = "doc:page:1"
        h = cache.content_hash("v1", "hello")
        cache.put_entry("extraction", key, value={"text": "hello"}, content_hash=h, algo_version="v1")
        got = cache.get_entry("extraction", key, expected_hash=h)
        assert got is not None
        assert got["value"]["text"] == "hello"


def test_changed_hash_misses():
    with tempfile.TemporaryDirectory() as td:
        os.environ["CSR_PHASE37_CACHE_DB"] = str(Path(td) / "t2.sqlite3")
        key = "doc:page:1"
        h1 = cache.content_hash("v1", "hello")
        cache.put_entry("extraction", key, value={"text": "hello"}, content_hash=h1, algo_version="v1")
        h2 = cache.content_hash("v1", "hello world")
        assert cache.get_entry("extraction", key, expected_hash=h2) is None