"""Root conftest.py — shared Playwright fixtures for the entire test suite."""

from __future__ import annotations

import base64
from pathlib import Path
from typing import Generator
from uuid import uuid4

import pytest
from playwright.sync_api import Browser, BrowserContext, Error, Page, Playwright, sync_playwright

from src.config import Settings, get_settings
from src.logging_config import get_logger

pytest_plugins = ["src.plugins.reporter_plugin", "src.plugins.metrics_plugin"]

logger = get_logger("pytest")


def pytest_configure(config: pytest.Config) -> None:
    """Create directories used by the reporting stack and configure HTML report output."""
    Path("reports/allure-results").mkdir(parents=True, exist_ok=True)
    Path("reports/screenshots").mkdir(parents=True, exist_ok=True)
    Path("reports/traces").mkdir(parents=True, exist_ok=True)


# ──────────────────────────────────────────────────────────────────────────────
# Settings fixture
# ──────────────────────────────────────────────────────────────────────────────


@pytest.fixture(scope="session")
def settings() -> Settings:
    """Return project settings (cached singleton)."""
    return get_settings()


# ──────────────────────────────────────────────────────────────────────────────
# Playwright core fixtures
# ──────────────────────────────────────────────────────────────────────────────


@pytest.fixture(scope="session")
def playwright_instance() -> Generator[Playwright, None, None]:
    """Session-scoped Playwright instance."""
    with sync_playwright() as pw:
        yield pw


@pytest.fixture(scope="session")
def browser(playwright_instance: Playwright, settings: Settings) -> Generator[Browser, None, None]:
    """Session-scoped browser — launched once, shared across all tests."""
    browser_type = getattr(playwright_instance, settings.browser)
    browser = browser_type.launch(
        headless=settings.headless,
        slow_mo=settings.slow_mo,
    )
    yield browser
    browser.close()


@pytest.fixture
def context(
    browser: Browser, settings: Settings, tmp_path: Path, request: pytest.FixtureRequest
) -> Generator[BrowserContext, None, None]:
    """Function-scoped browser context — isolated state per test."""
    context = browser.new_context(
        viewport={"width": 1280, "height": 720},
        record_video_dir=str(tmp_path / "videos") if settings.video != "off" else None,
    )
    context.set_default_timeout(settings.default_timeout)
    context.set_default_navigation_timeout(settings.navigation_timeout)

    if settings.tracing != "off":
        context.tracing.start(screenshots=True, snapshots=True, sources=True)

    videos = []
    if settings.video != "off":
        context.on("page", lambda page: videos.append(page.video))

    yield context

    failed = any(
        getattr(getattr(request.node, f"rep_{phase}", None), "failed", False)
        for phase in ("setup", "call")
    )
    keep_trace = settings.tracing == "on" or (settings.tracing == "retain-on-failure" and failed)
    if settings.tracing != "off":
        if keep_trace:
            path = Path("reports/traces") / f"{uuid4().hex}.zip"
            context.tracing.stop(path=str(path))
            import allure

            allure.attach.file(
                str(path), name="playwright_trace", attachment_type="application/zip"
            )
        else:
            context.tracing.stop()
    context.close()
    keep_video = settings.video == "on" or (settings.video == "retain-on-failure" and failed)
    if keep_video:
        import allure

        video_dir = Path("reports/videos")
        video_dir.mkdir(parents=True, exist_ok=True)
    for video in videos:
        if video is not None:
            if keep_video:
                path = video_dir / f"{uuid4().hex}.webm"
                video.save_as(path)
                allure.attach.file(str(path), name="playwright_video", attachment_type="video/webm")
            video.delete()


@pytest.fixture
def page(context: BrowserContext, request: pytest.FixtureRequest) -> Generator[Page, None, None]:
    """Function-scoped page — one page per test with auto-screenshot on failure."""
    page = context.new_page()
    request.node._artifact_page = page
    yield page


# ──────────────────────────────────────────────────────────────────────────────
# Auto-screenshot on failure
# ──────────────────────────────────────────────────────────────────────────────


@pytest.hookimpl(tryfirst=True)
def pytest_runtest_setup(item: pytest.Item) -> None:
    """Log when a test starts."""
    logger.info("test_start | test_name=%s", item.nodeid)


@pytest.hookimpl(tryfirst=True)
def pytest_runtest_teardown(item: pytest.Item, nextitem: pytest.Item | None) -> None:
    """Log when a test finishes."""
    logger.info("test_end | test_name=%s", item.nodeid)


@pytest.hookimpl(tryfirst=True, hookwrapper=True)
def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo):  # type: ignore[override]
    """Capture screenshot on test failure and attach to HTML / Allure report."""
    outcome = yield
    report = outcome.get_result()
    setattr(item, f"rep_{report.when}", report)

    if report.when == "call":
        logger.info(
            "test_result | test_name=%s status=%s duration_ms=%s",
            item.nodeid,
            report.outcome,
            int(report.duration * 1000),
        )

    if report.when in {"setup", "call"} and report.failed:
        _capture_failure_screenshot(item, report)


def _capture_failure_screenshot(item: pytest.Item, report: pytest.TestReport) -> None:
    """Save screenshot and attach to available reports."""
    page: Page | None = getattr(item, "_artifact_page", None)
    if page is None:
        return
    if page.is_closed():
        logger.warning("Cannot capture screenshot for %s: page is closed", item.nodeid)
        return

    screenshots_dir = Path(get_settings().screenshots_dir)
    screenshots_dir.mkdir(parents=True, exist_ok=True)

    screenshot_path = screenshots_dir / f"{uuid4().hex}.png"
    try:
        page.screenshot(path=str(screenshot_path), full_page=True)
    except Error:
        logger.exception("Could not capture screenshot for %s", item.nodeid)
        return

    import allure
    from pytest_html import extras as html_extras

    image = base64.b64encode(screenshot_path.read_bytes()).decode("ascii")
    report.extras = [*getattr(report, "extras", []), html_extras.png(image)]
    allure.attach.file(
        str(screenshot_path),
        name="screenshot_on_failure",
        attachment_type=allure.attachment_type.PNG,
    )
