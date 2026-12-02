"""Collect per-session pytest metrics without requiring an external service."""

from __future__ import annotations

import json
import os
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence
from uuid import uuid4

import pytest

PHASES = ("setup", "call", "teardown")
OUTCOMES = ("passed", "failed", "skipped", "xfailed", "xpassed", "error", "incomplete")


def pytest_configure(config: pytest.Config) -> None:
    """Register one collector per controller session, never on xdist workers."""
    if not hasattr(config, "workerinput"):
        config.pluginmanager.register(MetricsCollector(config), "execution-metrics-collector")


class MetricsCollector:
    """Aggregate phase reports on the pytest controller."""

    def __init__(self, config: pytest.Config) -> None:
        self.started_at = datetime.now(timezone.utc)
        self.start_time = time.perf_counter()
        self.run_id = uuid4().hex
        self.collected: int | None = None
        self.dist_each = config.getoption("dist", default="no") == "each"
        self.worker_collections: dict[str, int] = {}
        self.tests: dict[tuple[str, str | None], dict[str, dict[str, Any]]] = {}
        self.collection_errors: set[str] = set()
        self.worker_failures = 0

    def pytest_collection_finish(self, session: pytest.Session) -> None:
        if self.collected is None:
            self.collected = len(session.items)

    @pytest.hookimpl(optionalhook=True)
    def pytest_xdist_node_collection_finished(self, node: Any, ids: Sequence[str]) -> None:
        if self.collected is None:
            self.collected = len(ids)
        if self.dist_each:
            self.worker_collections[node.gateway.id] = len(ids)

    @pytest.hookimpl(optionalhook=True)
    def pytest_testnodedown(self, error: object | None) -> None:
        if error is not None:
            self.worker_failures += 1

    def pytest_collectreport(self, report: pytest.CollectReport) -> None:
        if report.failed:
            self.collection_errors.add(report.nodeid)

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        worker_id = getattr(report, "worker_id", None)
        if worker_id is None and hasattr(report, "node"):
            worker_id = report.node.gateway.id
        phases = self.tests.setdefault((report.nodeid, worker_id), {})
        if report.when not in PHASES:
            return
        phase: dict[str, Any] = {
            "outcome": report.outcome,
            "duration_seconds": report.duration,
        }
        if hasattr(report, "wasxfail"):
            phase["xfail"] = True
        elif report.when == "call" and report.failed:
            phase["strict_xpass"] = str(report.longrepr).startswith("[XPASS(strict)]")
        phases[report.when] = phase

    @staticmethod
    def _outcome(phases: dict[str, dict[str, Any]]) -> str:
        setup = phases.get("setup", {})
        call = phases.get("call", {})
        teardown = phases.get("teardown", {})
        if setup.get("outcome") == "failed" or teardown.get("outcome") == "failed":
            return "error"
        if "teardown" not in phases or not setup:
            return "incomplete"
        if setup.get("outcome") == "skipped":
            return "xfailed" if setup.get("xfail") else "skipped"
        if not call:
            return "incomplete"
        if call.get("strict_xpass") or (call.get("outcome") == "passed" and call.get("xfail")):
            return "xpassed"
        if call.get("outcome") == "skipped":
            return "xfailed" if call.get("xfail") else "skipped"
        if call.get("outcome") in {"passed", "failed"}:
            return str(call["outcome"])
        return "incomplete"

    @pytest.hookimpl(trylast=True)
    def pytest_sessionfinish(self, session: pytest.Session, exitstatus: int) -> None:
        tests = []
        counts: Counter[str] = Counter()
        for (nodeid, worker_id), phases in sorted(
            self.tests.items(), key=lambda item: (item[0][0], item[0][1] or "")
        ):
            outcome = self._outcome(phases)
            counts[outcome] += 1
            tests.append(
                {
                    "nodeid": nodeid,
                    "worker_id": worker_id,
                    "outcome": outcome,
                    "duration_seconds": sum(p["duration_seconds"] for p in phases.values()),
                    "phases": phases,
                }
            )
        collected = self.collected if self.collected is not None else session.testscollected
        expected = sum(self.worker_collections.values()) if self.dist_each else collected
        incomplete = (
            exitstatus in {2, 3, 4}
            or bool(self.collection_errors)
            or self.worker_failures > 0
            or counts["incomplete"] > 0
            or len(tests) < expected
        )
        metrics = {
            "schema_version": 1,
            "run_id": self.run_id,
            "started_at_utc": self.started_at.isoformat(),
            "finished_at_utc": datetime.now(timezone.utc).isoformat(),
            "exit_status": int(exitstatus),
            "incomplete": incomplete,
            "collected": collected,
            "executed": len(tests),
            "outcomes": {outcome: counts[outcome] for outcome in OUTCOMES},
            "collection_errors": len(self.collection_errors),
            "worker_failures": self.worker_failures,
            "session_duration_seconds": time.perf_counter() - self.start_time,
            "test_duration_seconds": sum(test["duration_seconds"] for test in tests),
            "retry_information": {"available": False},
            "tests": tests,
        }
        summary = self._summary(metrics)
        directory = Path("reports") / "metrics" / self.run_id
        try:
            directory.mkdir(parents=True, exist_ok=False)
            (directory / "metrics.json").write_text(
                json.dumps(metrics, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
            )
            (directory / "summary.md").write_text(summary, encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            print(f"WARNING: Could not write test metrics: {exc}", file=sys.stderr)
        else:
            print(f"\nTest metrics: {directory}")

        summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
        if summary_path:
            try:
                with Path(summary_path).open("a", encoding="utf-8") as output:
                    output.write("\n" + summary)
            except (OSError, UnicodeError) as exc:
                print(f"WARNING: Could not write metrics job summary: {exc}", file=sys.stderr)

    @staticmethod
    def _summary(metrics: dict[str, Any]) -> str:
        counts = metrics["outcomes"]
        rows = "\n".join(f"| {outcome} | {counts[outcome]} |" for outcome in OUTCOMES)
        return (
            f"## Test execution metrics (`{metrics['run_id']}`)\n\n"
            f"Collected: {metrics['collected']}; executed: {metrics['executed']}; "
            f"incomplete: {str(metrics['incomplete']).lower()}; "
            f"exit status: {metrics['exit_status']}.\n\n"
            f"| Outcome | Tests |\n| --- | ---: |\n{rows}\n\n"
            f"Session wall time: {metrics['session_duration_seconds']:.3f}s; "
            f"sum of test phase times: {metrics['test_duration_seconds']:.3f}s.\n\n"
            f"Collection errors: {metrics['collection_errors']}; "
            f"worker failures: {metrics['worker_failures']}. "
            "Test retry information: unavailable.\n"
        )
