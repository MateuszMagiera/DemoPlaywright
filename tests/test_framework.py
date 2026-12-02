"""Regression tests for the browser fixture and its diagnostic artifacts."""

import os
from pathlib import Path

import pytest

pytest_plugins = ["pytester"]
ORIGINAL_HOME = os.environ.get("HOME")


@pytest.mark.parametrize(
    ("mode", "keep_pass", "keep_fail"),
    [("off", False, False), ("on", True, True), ("retain-on-failure", False, True)],
)
def test_browser_artifact_retention(
    pytester: pytest.Pytester,
    monkeypatch: pytest.MonkeyPatch,
    mode: str,
    keep_pass: bool,
    keep_fail: bool,
) -> None:
    root = Path(__file__).resolve().parents[1]
    pytester.makeconftest((root / "conftest.py").read_text(encoding="utf-8"))
    pytester.makeini("[pytest]\naddopts = -q\n")
    pytester.makepyfile(
        """
        def test_pass(page):
            page.set_content("<h1>pass</h1>")

        def test_fail(page):
            page.set_content("<h1>fail</h1>")
            assert False
        """
    )
    monkeypatch.setenv("TRACING", mode)
    monkeypatch.setenv("VIDEO", mode)
    monkeypatch.setenv("BROWSER", "chromium")
    monkeypatch.setenv("HEADLESS", "true")
    if ORIGINAL_HOME:
        monkeypatch.setenv("HOME", ORIGINAL_HOME)
    result = pytester.runpytest_subprocess("--html=reports/report.html", "--self-contained-html")
    result.assert_outcomes(passed=1, failed=1)

    reports = pytester.path / "reports"
    expected_count = int(keep_pass) + int(keep_fail)
    assert len(list((reports / "traces").glob("*.zip"))) == expected_count
    assert len(list((reports / "videos").glob("*.webm"))) == expected_count
    assert len(list((reports / "screenshots").glob("*.png"))) == 1
    assert "data:image/png;base64" in (reports / "report.html").read_text(encoding="utf-8")


def test_page_navigation_uses_configured_base_url(monkeypatch: pytest.MonkeyPatch) -> None:
    from unittest.mock import Mock

    from src.config import get_settings
    from src.pages.forms.text_box_page import TextBoxPage

    monkeypatch.setenv("BASE_URL", "https://example.test/alternate/")
    get_settings.cache_clear()
    try:
        page = Mock()
        TextBoxPage(page).navigate()
        page.goto.assert_called_once_with("https://example.test/alternate/text-box")
    finally:
        get_settings.cache_clear()


def test_artifacts_for_setup_failures_and_parallel_tests(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = Path(__file__).resolve().parents[1]
    pytester.makeconftest((root / "conftest.py").read_text(encoding="utf-8"))
    pytester.makeini("[pytest]\naddopts = -q\n")
    pytester.makepyfile(
        """
        import pytest

        @pytest.fixture
        def broken(page):
            page.set_content("<h1>setup failed</h1>")
            raise RuntimeError("setup failed")

        def test_setup_failure(broken):
            pass

        @pytest.mark.parametrize("index", [1, 2])
        def test_parallel_failure(page, index):
            page.set_content("<h1>call failed</h1>")
            assert False
        """
    )
    monkeypatch.setenv("TRACING", "retain-on-failure")
    monkeypatch.setenv("VIDEO", "retain-on-failure")
    monkeypatch.setenv("BROWSER", "chromium")
    monkeypatch.setenv("HEADLESS", "true")
    if ORIGINAL_HOME:
        monkeypatch.setenv("HOME", ORIGINAL_HOME)
    result = pytester.runpytest_subprocess("-n", "2")
    result.assert_outcomes(failed=2, errors=1)
    reports = pytester.path / "reports"
    assert len(list((reports / "traces").glob("*.zip"))) == 3
    assert len(list((reports / "videos").glob("*.webm"))) == 3
    assert len(list((reports / "screenshots").glob("*.png"))) == 3
