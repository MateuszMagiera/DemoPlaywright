# DemoPlaywright — QA automation showcase

[![Tests](https://github.com/MateuszMagiera/DemoPlaywright/actions/workflows/tests.yml/badge.svg)](https://github.com/MateuszMagiera/DemoPlaywright/actions/workflows/tests.yml)

A Python and Playwright test-automation portfolio targeting [DemoQA](https://demoqa.com)
and [JSONPlaceholder](https://jsonplaceholder.typicode.com). It demonstrates page objects,
isolated browser contexts, parametrized UI tests, asynchronous API clients and mocking, Pact
consumer/provider verification, and diagnostic reports in GitHub Actions.

## Setup

The supported version is **Python 3.12**. The commands below use Windows PowerShell; on Linux
or macOS, use `.venv/bin/python` instead of `.venv\Scripts\python.exe`.

```powershell
git clone https://github.com/MateuszMagiera/DemoPlaywright.git
cd DemoPlaywright
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pip install --no-deps -e .
.\.venv\Scripts\python.exe -m playwright install chromium
Copy-Item .env.example .env
```

In Linux CI, `playwright install --with-deps chromium` also installs system browser libraries.
Installations are pinned by `requirements.lock`, including transitive dependencies. To refresh
the lock after changing `pyproject.toml`, install pip-tools and run
`python -m pip install pip-tools`, then
`python -m piptools compile --extra dev --generate-hashes pyproject.toml -o requirements.lock`.
Pact is pinned to 2.3.3 because these examples use its legacy API. Its v3 migration remains
future work. The Pact wheel provides platform-specific tooling; use a supported 64-bit platform.

## Run tests

Run from the repository root, using the virtual environment's Python:

```powershell
# Deterministic API tests; no public services or browser required
.\.venv\Scripts\python.exe -m pytest tests\api -m "not live"

# Browser fixture and artifact regression tests (local Chromium required)
.\.venv\Scripts\python.exe -m pytest tests\test_framework.py
.\.venv\Scripts\python.exe -m pytest tests\test_contract_validation.py tests\test_notifier.py

# DemoQA UI tests, or just their smoke subset
.\.venv\Scripts\python.exe -m pytest tests\functional
.\.venv\Scripts\python.exe -m pytest tests\functional -m smoke

# Live JSONPlaceholder API tests
.\.venv\Scripts\python.exe -m pytest tests\api -m live

# Generate a Pact, then verify it against the live provider
.\.venv\Scripts\python.exe -m pytest tests\contract\test_user_consumer.py
.\.venv\Scripts\python.exe -m pytest tests\contract\test_user_provider.py

# Quality checks
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m mypy --no-warn-return-any src\
```

The consumer tests write `pacts\myapp-reqres.json`; provider verification fails if it is
missing or incomplete. Set `PACT_DIR` for a different shared output directory. Generate a fresh contract before
verification. These tests are a Pact demonstration against a public demo API, not verification
of a provider we own or deploy. ReqRes may change its responses, require credentials, or impose
rate limits; DemoQA and JSONPlaceholder are also external dependencies. Failures in those checks
do not necessarily indicate a framework defect.

The API client retries transient failures for idempotent HTTP methods by default. POST and PATCH
are not retried unless `retry_non_idempotent=True` is explicitly selected for an endpoint where
repeating the request is safe.

The test strategy separates deterministic unit/mocked and consumer-contract checks from live
integration against public demo services. Mocked cases cover auth, boundary/error responses, and
transient failures; live checks demonstrate browser/API/provider integration, but are not evidence
of coverage for a production application owned by this project.

Markers distinguish `live`, `functional`, `api`, `contract`, `smoke`, `regression`, and `slow`
tests. The marker names for performance, security, accessibility, visual, and AI tests are
reserved; they do not imply those suites are implemented.

## Configuration and reports

Settings are read from `.env` or environment variables. `BASE_URL` changes the UI target;
the replacement must expose compatible DemoQA paths and behavior.

| Variable | Default | Purpose |
|---|---|---|
| `BASE_URL` | `https://demoqa.com` | UI target |
| `BROWSER` | `chromium` | `chromium`, `firefox`, or `webkit` |
| `HEADLESS` | `true` | Run without a visible browser |
| `SLOW_MO` | `0` | Delay browser actions, in milliseconds |
| `DEFAULT_TIMEOUT`, `NAVIGATION_TIMEOUT` | `30000` | Playwright timeouts, in milliseconds |
| `TRACING`, `VIDEO` | `retain-on-failure` | `off`, `on`, or `retain-on-failure` |

Install additional browsers with `python -m playwright install firefox webkit` before selecting
them. Chromium is the browser exercised by CI.

Pytest generates `reports\report.html` and Allure results in `reports\allure-results`.
Screenshots are captured on browser test failures; retained traces and videos are saved in
`reports\traces` and `reports\videos` and attached to Allure. Artifact names are unique across
parallel tests. View a trace with `python -m playwright show-trace <trace.zip>`; generate an
Allure report with the separately installed Allure CLI (`allure serve reports\allure-results`).
Generated reports, logs, and pacts are not committed.

### Test execution metrics

Every pytest session that reaches session finish writes `reports\metrics\<run-id>\metrics.json` and `summary.md`. Each
invocation gets its own directory, including consecutive invocations in the same CI job.
The Markdown summary is also appended to the GitHub Actions step summary when available.
If a metrics file or step summary cannot be written, a warning is printed and the original
pytest exit status is preserved.

The versioned JSON contains session timestamps, exit status, collected and executed counts,
outcome totals, collection-error and xdist worker-failure counts, and per-test phase results.
`collected` counts selected test IDs; `executed` counts observed test executions, including
incomplete executions. With xdist's `--dist=each`, each worker's execution is counted separately,
so `executed` can exceed `collected`. A setup or teardown failure is an `error`, taking
precedence over a call failure so that each execution has one final outcome. Expected failures
and unexpected passes have separate outcomes, including strict unexpected passes. Runs stopped
before all selected tests finish, interrupted sessions, collection errors, and worker failures
are marked incomplete. An empty selection is not itself incomplete.

Per-test duration is the sum of observed setup, call, and teardown report durations. The sum of
test durations is not wall-clock time, particularly when tests run in parallel. Session duration
is measured separately as wall-clock time. No pytest test-retry plugin is currently configured;
retry information is marked unavailable, not zero. HTTP request retries in the API client are
not test retries.

Metrics do not include captured output, exception messages, or environment dumps. Test node IDs
and parameter values can nevertheless contain sensitive data; avoid putting secrets in test IDs.
Existing CI diagnostics artifacts include the metrics files, subject to GitHub's retention and
usage limits. These are per-run artifacts, not historical trend storage, and no unlimited free
hosted usage is implied.

## CI

The [test workflow](.github/workflows/tests.yml) is the pull-request gate: quality checks and
deterministic tests run on Windows and Linux, including mocked API tests, browser-fixture
regressions, and the Pact consumer contract. It does not depend on public services.
The [live-checks workflow](.github/workflows/live-checks.yml) runs the DemoQA browser suite,
JSONPlaceholder API checks, and ReqRes provider verification on pushes to `main`/`master`, weekly,
or manually. Those checks can fail when external targets are unavailable and are reported
separately from pull-request validation. Reports are uploaded even when a live test job fails.
On successful pushes to `main` or `master`, the browser suite's Allure report is deployed to
GitHub Pages if Pages is configured for GitHub Actions. The pytest-html report remains available
at `pytest-html/` under the Pages site. The published report covers only the latest successful
browser run, not the other jobs or historical trends.

GitHub Pages is public for this repository. Allure results can include captured output and
attachments, so do not publish secrets or sensitive test data in them.

The [security workflow](.github/workflows/security.yml) runs Bandit and audits the installed
dependency environment with pip-audit. Findings cause a failing step and are uploaded as
artifacts; a passing scan is not a security guarantee.

## Layout

- `src\pages` — Playwright page objects for forms, widgets, alerts, and windows.
- `src\api`, `src\models` — async API client, authentication helpers, and response models.
- `tests\functional`, `tests\api`, `tests\contract` — browser, API, and Pact examples.
- `conftest.py`, `src\plugins` — browser lifecycle, diagnostics, and test summaries.

The other agent-framework documents in the repository are separate reference material and are
not required to run the QA showcase.
