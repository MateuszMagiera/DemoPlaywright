"""Regression tests for per-session execution metrics."""

import json
import os
from pathlib import Path

import pytest

pytest_plugins = ["pytester"]


@pytest.fixture
def metrics_project(pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch) -> pytest.Pytester:
    root = Path(__file__).resolve().parents[1]
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join([str(root), os.environ.get("PYTHONPATH", "")]))
    monkeypatch.setenv("PYTHONIOENCODING", "utf-8")
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    pytester.makeini("[pytest]\naddopts = -q\n")
    pytester.makeconftest('pytest_plugins = ["src.plugins.metrics_plugin"]')
    return pytester


def read_runs(pytester: pytest.Pytester) -> list[dict]:
    return [
        json.loads(path.read_text(encoding="utf-8"))
        for path in sorted((pytester.path / "reports" / "metrics").glob("*/metrics.json"))
    ]


def test_outcomes_and_phase_durations(metrics_project: pytest.Pytester) -> None:
    metrics_project.makepyfile(
        """
        import pytest

        def test_pass(): pass
        def test_fail(): assert False
        @pytest.mark.skip(reason="skip")
        def test_skip(): pass
        @pytest.mark.xfail(reason="expected")
        def test_xfail(): assert False
        @pytest.mark.xfail(reason="unexpected")
        def test_xpass(): pass
        @pytest.mark.xfail(reason="strict", strict=True)
        def test_strict_xpass(): pass
        @pytest.fixture
        def bad_setup(): raise RuntimeError("setup")
        def test_setup_error(bad_setup): pass
        @pytest.fixture
        def bad_teardown():
            yield
            raise RuntimeError("teardown")
        def test_teardown_error(bad_teardown): pass
        """
    )
    result = metrics_project.runpytest_subprocess()
    result.assert_outcomes(passed=2, failed=2, skipped=1, xfailed=1, xpassed=1, errors=2)
    metrics = read_runs(metrics_project)[0]
    assert metrics["schema_version"] == 1
    assert metrics["collected"] == metrics["executed"] == 8
    assert metrics["outcomes"] == {
        "passed": 1,
        "failed": 1,
        "skipped": 1,
        "xfailed": 1,
        "xpassed": 2,
        "error": 2,
        "incomplete": 0,
    }
    assert not metrics["incomplete"]
    assert metrics["exit_status"] == 1
    assert metrics["retry_information"] == {"available": False}
    assert metrics["session_duration_seconds"] > 0
    assert metrics["test_duration_seconds"] == pytest.approx(
        sum(test["duration_seconds"] for test in metrics["tests"])
    )
    for test in metrics["tests"]:
        assert test["duration_seconds"] == pytest.approx(
            sum(phase["duration_seconds"] for phase in test["phases"].values())
        )
    assert len(list((metrics_project.path / "reports" / "metrics").glob("*/summary.md"))) == 1


def test_parallel_and_multiple_runs(
    metrics_project: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    summary = metrics_project.path / "job-summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    metrics_project.makepyfile(
        """
        import pytest
        @pytest.mark.parametrize("index", range(4))
        def test_parallel(index): assert index != 2
        """
    )
    for args in (("-n", "2"), ()):
        result = metrics_project.runpytest_subprocess(*args)
        result.assert_outcomes(passed=3, failed=1)
    runs = read_runs(metrics_project)
    assert len(runs) == 2
    assert len({run["run_id"] for run in runs}) == 2
    for run in runs:
        assert run["collected"] == run["executed"] == 4
        assert run["outcomes"]["passed"] == 3
        assert run["outcomes"]["failed"] == 1
        assert not run["incomplete"]
    assert summary.read_text(encoding="utf-8").count("## Test execution metrics") == 2


def test_parallel_each_counts_executions_per_worker(metrics_project: pytest.Pytester) -> None:
    metrics_project.makepyfile("def test_ok(): pass")
    result = metrics_project.runpytest_subprocess("-n", "2", "--dist=each")
    result.assert_outcomes(passed=2)
    metrics = read_runs(metrics_project)[0]
    assert metrics["collected"] == 1
    assert metrics["executed"] == metrics["outcomes"]["passed"] == 2
    assert len({test["worker_id"] for test in metrics["tests"]}) == 2
    assert not metrics["incomplete"]


def test_parallel_each_stopped_early_is_incomplete(metrics_project: pytest.Pytester) -> None:
    metrics_project.makepyfile(
        """
        import time
        import pytest
        def test_failure(): assert False
        @pytest.mark.parametrize("index", range(10))
        def test_unreached(index): time.sleep(0.1)
        """
    )
    result = metrics_project.runpytest_subprocess("-n", "2", "--dist=each", "-x")
    assert result.ret in {pytest.ExitCode.TESTS_FAILED, pytest.ExitCode.INTERRUPTED}
    metrics = read_runs(metrics_project)[0]
    assert metrics["collected"] == 11
    assert metrics["executed"] < 22
    assert metrics["incomplete"]


def test_multiple_sessions_in_one_process_have_isolated_state(
    metrics_project: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1")
    metrics_project.makepyfile("def test_ok(): pass")
    for _ in range(2):
        result = metrics_project.runpytest_inprocess()
        result.assert_outcomes(passed=1)
    runs = read_runs(metrics_project)
    assert len(runs) == 2
    assert all(run["executed"] == run["outcomes"]["passed"] == 1 for run in runs)


def test_collection_failure_and_empty_selection(metrics_project: pytest.Pytester) -> None:
    path = metrics_project.makepyfile("raise RuntimeError('collection failure')")
    result = metrics_project.runpytest_subprocess()
    assert result.ret == pytest.ExitCode.INTERRUPTED
    failed = read_runs(metrics_project)[0]
    assert failed["collection_errors"] == 1
    assert failed["incomplete"]
    assert failed["executed"] == 0
    path.write_text("def test_ok(): pass\n", encoding="utf-8")
    result = metrics_project.runpytest_subprocess("-k", "does_not_match")
    assert result.ret == pytest.ExitCode.NO_TESTS_COLLECTED
    runs = read_runs(metrics_project)
    empty = next(run for run in runs if run["exit_status"] == 5)
    assert empty["collected"] == empty["executed"] == 0
    assert not empty["incomplete"]


def test_parallel_collection_error_is_not_double_counted(metrics_project: pytest.Pytester) -> None:
    metrics_project.makepyfile("raise RuntimeError('collection failure')")
    result = metrics_project.runpytest_subprocess("-n", "2")
    assert result.ret != pytest.ExitCode.OK
    metrics = read_runs(metrics_project)[0]
    assert metrics["collection_errors"] == 1
    assert metrics["incomplete"]
    assert metrics["executed"] == 0


def test_interrupted_and_stopped_sessions(metrics_project: pytest.Pytester) -> None:
    metrics_project.makepyfile(
        """
        import pytest
        def test_interrupt(): pytest.exit("stop", returncode=2)
        def test_unreached(): pass
        """
    )
    result = metrics_project.runpytest_subprocess()
    assert result.ret == pytest.ExitCode.INTERRUPTED
    metrics = read_runs(metrics_project)[0]
    assert metrics["collected"] == 2
    assert metrics["executed"] < 2
    assert metrics["incomplete"]


def test_stopping_after_failure_marks_unexecuted_tests(metrics_project: pytest.Pytester) -> None:
    metrics_project.makepyfile(
        """
        def test_failure(): assert False
        def test_unreached(): pass
        """
    )
    result = metrics_project.runpytest_subprocess("-x")
    assert result.ret == pytest.ExitCode.TESTS_FAILED
    metrics = read_runs(metrics_project)[0]
    assert metrics["collected"] == 2
    assert metrics["executed"] == 1
    assert metrics["incomplete"]


def test_worker_failure_is_reported_as_incomplete(metrics_project: pytest.Pytester) -> None:
    metrics_project.makepyfile(
        """
        import os
        def test_crash(): os._exit(1)
        """
    )
    result = metrics_project.runpytest_subprocess("-n", "1", "--max-worker-restart=0")
    assert result.ret != pytest.ExitCode.OK
    metrics = read_runs(metrics_project)[0]
    assert metrics["worker_failures"] == 1
    assert metrics["incomplete"]
    assert metrics["outcomes"]["incomplete"] == 1


def test_teardown_error_takes_precedence_over_call_failure(
    metrics_project: pytest.Pytester,
) -> None:
    metrics_project.makepyfile(
        """
        import pytest
        @pytest.fixture
        def broken():
            yield
            raise RuntimeError("teardown")
        def test_failure(broken): assert False
        """
    )
    result = metrics_project.runpytest_subprocess()
    result.assert_outcomes(failed=1, errors=1)
    metrics = read_runs(metrics_project)[0]
    assert metrics["executed"] == 1
    assert metrics["outcomes"]["error"] == 1
    assert metrics["outcomes"]["failed"] == 0


@pytest.mark.parametrize("failing", [False, True])
def test_metrics_write_failure_preserves_exit_status(
    metrics_project: pytest.Pytester, failing: bool
) -> None:
    reports = metrics_project.path / "reports"
    reports.mkdir()
    (reports / "metrics").write_text("not a directory", encoding="utf-8")
    metrics_project.makepyfile(f"def test_result(): assert {not failing}\n")
    result = metrics_project.runpytest_subprocess()
    assert result.ret == (pytest.ExitCode.TESTS_FAILED if failing else pytest.ExitCode.OK)
    assert "WARNING: Could not write test metrics:" in result.stderr.str()


def test_job_summary_write_failure_is_nonfatal(
    metrics_project: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(metrics_project.path))
    metrics_project.makepyfile("def test_ok(): pass")
    result = metrics_project.runpytest_subprocess()
    result.assert_outcomes(passed=1)
    assert "WARNING: Could not write metrics job summary:" in result.stderr.str()
    assert len(read_runs(metrics_project)) == 1
