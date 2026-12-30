"""Item 4 (P3): PRD §8 performance targets on a 10k-file project (slow)."""

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def _load_bench():
    spec = importlib.util.spec_from_file_location("sup_bench", ROOT / "scripts" / "bench.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.mark.slow
def test_perf_targets_10k_files():
    bench = _load_bench()
    result = bench.run_bench(10000)
    assert result["files"] == 10000
    assert result["snapshot_sec"] < 5.0, result
    assert result["builtin_p95_sec"] < 1.0, result
    assert result["watch_incremental_sec"] < 0.5, result
    assert result["ok"] is True
    # 增量只重跑受影响的规则（改 1 个 .ts：no_debug + asset_refs），其余复用
    assert result["incremental_rules_executed"] <= 3, result
    assert result["incremental_rules_reused"] >= 5, result
