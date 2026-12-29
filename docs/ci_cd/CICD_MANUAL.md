# CI/CD Manual

**Last Updated:** 2026-11-26
**Version:** 0.29.6
**Status:** Current

## Table of Contents

1. [Introduction](#introduction)
2. [For Developers](#for-developers)
3. [For Code Reviewers](#for-code-reviewers)
4. [For Maintainers](#for-maintainers)
5. [Developer Workflow](#developer-workflow)
6. [Maintainer Runbooks](#maintainer-runbooks)
7. [Quality Gates and Merge Criteria](#quality-gates-and-merge-criteria)
8. [Troubleshooting by Failing Job](#troubleshooting-by-failing-job)
9. [References](#references)

---

## Introduction

### What is CI/CD?

**Continuous Integration (CI):**

- Automatically test code on every commit
- Catch bugs early before they reach production
- Ensure code quality through automated checks

**Continuous Deployment (CD):**

- Automatically deploy passing code
- Reduce manual deployment errors
- Enable rapid iteration

### Our CI/CD Stack

```bash
GitHub Actions     # CI/CD platform
├── Conda          # Environment management
├── Pytest         # Test framework
├── Coverage.py    # Coverage tracking
├── Codecov        # Coverage reporting
├── Pre-commit     # Local quality checks
└── Artifacts      # Build outputs
```

### Pipeline Overview

```mermaid
graph LR
    A[Developer] -->|git push| B[GitHub]
    B --> C{Trigger CI}
    C --> D[Lint]
    C --> E[Test Matrix]
    D --> F[Build]
    E --> F
    E --> G[Integration]
    F --> H[Quality Gate]
    G --> H
    H -->|Pass| I[Merge Allowed]
    H -->|Fail| J[Fix Required]
    I --> K[Deploy]
```

---

## For Developers

### Daily Workflow

#### 1. Before You Start Coding

**Ensure pre-commit hooks are installed:**

```bash
pre-commit install
```

**Pull latest changes:**

```bash
git checkout develop
git pull origin develop
git checkout -b feature/your-feature
```

#### 2. While Coding

**Run tests frequently:**

```bash
cd src
pytest tests/ -v
```

**Check specific module:**

```bash
pytest tests/unit/test_demo_mode.py -v
```

**Watch mode (if pytest-watch installed):**

```bash
mkdir -p tmp  # the repo's gitignored temp root; never /tmp
uv pip compile pyproject.toml \
  --extra juniper-data \
  --extra juniper-cascor \
  --extra observability \
  -o tmp/requirements.lock.check
tail -n +3 requirements.lock > tmp/lock_body
tail -n +3 tmp/requirements.lock.check > tmp/check_body
diff -u tmp/lock_body tmp/check_body
```

**Run documentation link validation (matches CI docs job):**

```bash
python scripts/check_doc_links.py \
  --exclude templates --exclude history \
  --exclude pull_requests --exclude releases \
  --exclude analysis --exclude fixes --exclude development \
  --exclude CHANGELOG.md \
  --cross-repo skip
```

**Fix any formatting issues:**

```bash
black src/ --line-length=120
isort src/ --profile=black
```

**Run full test suite with coverage:**

```bash
cd src
pytest tests/ --cov=. --cov-report=term-missing
```

**Check coverage meets minimum (60%):**

```bash
# Look for line:
# TOTAL    1234   456    63%
# Must be ≥60%
```

#### 4. Committing

**Stage your changes:**

```bash
git add src/your_file.py tests/unit/test_your_file.py
```

**Commit (hooks run automatically):**

```bash
git commit -m "feat: Add new feature

- Implement feature X
- Add tests for feature X
- Update documentation
"
```

**If hooks fail:**

```bash
# Hooks auto-fix most issues, so:
git add .
git commit -m "feat: Add new feature"  # Try again
```

**Push to GitHub:**

```bash
git push origin feature/your-feature
```

#### 5. Creating Pull Request

**On GitHub:**

1. Navigate to repository
2. Click "Pull requests" → "New pull request"
3. Base: `develop`, Compare: `feature/your-feature`
4. Fill in PR template:
   - **Title:** Brief description
   - **Description:** What changed and why
   - **Tests:** Note test coverage
   - **Screenshots:** If UI changes

**Example PR description:**

```markdown
## Summary
Add pause/resume functionality to demo mode

## Changes
- Added `pause()` and `resume()` methods to DemoMode class
- Implemented thread-safe control flow using Events
- Added 8 new tests for pause/resume functionality

## Testing
- All existing tests pass
- Coverage increased from 78% → 84%
- Manually tested pause/resume in demo mode

## Checklist
- [x] Tests added/updated
- [x] Documentation updated
- [x] Coverage maintained/increased
- [x] Pre-commit hooks pass
```

#### 6. Monitoring CI

**Watch CI progress:**

1. Go to "Checks" tab on your PR
2. Watch jobs complete:
   - ✓ Pre-commit (~2 min)
   - ✓ Unit Tests Python 3.12/3.13/3.14 (~8 min each); the informational Python 3.15 leg can fail without blocking the PR
   - ✓ Integration Tests (~5 min, PR/main/develop)
   - ✓ Build (~2 min)
   - ✓ Lockfile Freshness (~1 min)
   - ✓ Documentation Links (~1 min)
   - ✓ Quality Gate (~30 sec)

**If CI fails:**

1. Click on failed job
2. Expand failed step
3. Read error message
4. Fix locally
5. Push fix:

   ```bash
   git add .
   git commit -m "fix: Address CI failure"
   git push
   ```

#### 7. Addressing Review Comments

**Make requested changes:**

```bash
# Make changes
vim src/your_file.py

# Test locally
pytest tests/unit/test_your_file.py -v

# Commit
git add src/your_file.py
git commit -m "Address review feedback: improve error handling"
git push
```

```markdown
**CI runs again automatically on each push**
```

#### 8. After Merge

**Clean up local branch:**

```bash
git checkout develop
git pull origin develop
git branch -d feature/your-feature
```

### Writing Tests

#### Test File Placement

**Follow mirror structure:**

```bash
src/demo_mode.py           → src/tests/unit/test_demo_mode.py
src/config_manager.py      → src/tests/unit/test_config_manager.py
src/communication/websocket_manager.py → src/tests/unit/test_websocket_manager.py
```

#### Which lane runs the file

The required unit job collects by path. The `unit` marker does not put a file on that job. `ci.yml` job `unit-tests` runs:

```bash
python -m pytest \
  -m "not requires_cascor and not requires_server and not slow" \
  src/tests/unit/ src/tests/regression/ src/tests/contract/ src/tests/performance/
```

`integration-tests` names only `src/tests/integration`. `ui-tests` names only `src/tests/ui`. `scheduled-tests.yml` passes no path, so pytest uses `testpaths = ["src/tests"]` from `pyproject.toml`, and selects `-m "slow or integration"`. That marker drops an unmarked module. `src/tests/conftest.py` does not add a marker by directory.

A `test_*.py` placed directly in `src/tests/` is on none of those path lists. `TestEveryTestDirectoryIsNamedBySomeLane` in `src/tests/regression/test_ci_lane_wiring.py` walks subdirectories only, so it cannot see that file. `TestNoTestModuleSitsAtTheTopOfTheTestTree` in the same module fails the unit lane when one is present.

From #516 (2026-08-25) until 2026-10-29, `test_memory_budget_check.py` sat at the top of `src/tests/`.
Its 40 tests, the negative controls for `util/memory_budget_check.py`, ran in no lane.
They now live at `src/tests/unit/test_memory_budget_check.py`.
The module's `pytestmark = pytest.mark.unit` is for `pytest -m unit` (the quick-start command).
This job's selector is negative, so the marker is not what runs the file. The path is.
From that file the repo root is `Path(__file__).parents[3]`.
A shallower path raises `FileNotFoundError` while the module is collected.

#### Test Naming

```python
# File: tests/unit/test_demo_mode.py
class TestDemoMode:
    """Test suite for DemoMode class."""

    def test_start_stop(self):
        """Test starting and stopping demo mode."""
        pass

    def test_thread_safety(self):
        """Test concurrent access to demo mode state."""
        pass
```

#### Test Structure

```python
def test_feature():
    """Test description."""
    # Arrange: Set up test data
    demo = DemoMode()

    # Act: Perform action
    demo.start()
    state = demo.get_current_state()

    # Assert: Verify result
    assert state['running'] is True

    # Cleanup
    demo.stop()
```

#### Coverage Goals

**By module priority:**

```python
# P0: Critical modules - 100% target
config_manager.py
demo_mode.py
communication/websocket_manager.py

# P1: Core modules - 80% target
backend/cascor_integration.py
logger/logger.py

# P2: Frontend - 60% target
frontend/dashboard_manager.py
frontend/components/*.py
```

#### Running Specific Tests

```bash
# Single test
pytest tests/unit/test_demo_mode.py::test_start_stop -v

# Test class
pytest tests/unit/test_demo_mode.py::TestDemoMode -v

# By marker
pytest -m unit -v
pytest -m integration -v
pytest -m "not slow" -v
```

### Coverage Workflow

#### Generate Coverage Report

```bash
cd src
pytest tests/ --cov=. --cov-report=html --cov-report=term-missing
```

#### View HTML Report

```bash
# macOS
open ../reports/coverage/index.html

# Linux
xdg-open ../reports/coverage/index.html

# Windows
start ../reports/coverage/index.html
```

#### Identify Gaps

**In coverage report:**

1. Click on file name
2. Red lines = not covered
3. Yellow lines = partially covered (branches)
4. Green lines = covered

**Focus on:**

- Error handling paths
- Edge cases
- Branch conditions
- Uncovered functions

#### Write Tests for Gaps

```python
# Coverage shows line 45 uncovered:
def process_data(data):
    if not data:
        return None  # Line 45 - RED
    return transform(data)

# Add test:
def test_process_data_empty():
    """Test process_data with empty input."""
    assert process_data(None) is None
    assert process_data([]) is None
    assert process_data({}) is None
```

### Common Development Scenarios

#### Scenario 1: Quick Fix

```bash
# 1. Create branch
git checkout -b fix/quick-fix

# 2. Make change
vim src/config_manager.py

# 3. Test
pytest tests/unit/test_config_manager.py -v

# 4. Commit
git add src/config_manager.py
git commit -m "fix: Handle None in config validation"

# 5. Push
git push origin fix/quick-fix

# 6. Create PR
# GitHub UI → Create pull request

# 7. Wait for CI (should be fast for small fix)

# 8. Merge when approved and CI passes
```

#### Scenario 2: Large Feature

```bash
# 1. Create feature branch
git checkout -b feature/large-feature

# 2. Work in small commits
git commit -m "feat: Add database schema"
git commit -m "feat: Implement database layer"
git commit -m "test: Add database tests"
git commit -m "docs: Update database documentation"

# 3. Keep up to date with develop
git fetch origin
git rebase origin/develop

# 4. Run full test suite before PR
cd src
pytest tests/ --cov=. --cov-report=term

# 5. Create PR when complete
# 6. Address review feedback
# 7. Merge when approved
```

#### Scenario 3: Debugging Test Failure

```bash
# 1. Test fails in CI but passes locally
# Check Python version
python --version  # Local

# 2. Test with CI Python versions
conda create -n test-py311 python=3.11
conda activate test-py311
pip install -r conf/requirements.txt
cd src && pytest tests/ -v

# 3. Identify issue (e.g., Python 3.11 incompatibility)

# 4. Fix
vim src/problematic_file.py

# 5. Test with all versions
for ver in 3.11 3.12 3.13; do
    conda activate test-py${ver}
    pytest tests/ -v
done

# 6. Commit fix
git commit -am "fix: Ensure compatibility with Python 3.11+"
git push
```

---

## For Code Reviewers

### Review Checklist

#### Before Looking at Code

**Check CI status:**

- [ ] All jobs passed (green checkmarks)
- [ ] Coverage maintained or increased
- [ ] No security warnings
- [ ] Artifacts generated successfully

**If CI failed:**

1. Don't review code yet
2. Comment: "Please fix CI failures before review"
3. Wait for green build

#### Code Quality Review

**Check for:**

- [ ] Code follows project style (Black/isort formatted)
- [ ] No unused imports or variables
- [ ] Proper error handling
- [ ] No hardcoded credentials or secrets
- [ ] Thread safety (locks for shared state)
- [ ] Bounded collections (no memory leaks)
- [ ] Docstrings for public methods
- [ ] Type hints where appropriate

#### Test Coverage Review

**Check coverage report:**

1. Go to PR → Checks → Test job → Coverage
2. Look for coverage percentage
3. Expand coverage details

**Verify:**

- [ ] New code has tests
- [ ] Coverage hasn't decreased
- [ ] Critical paths 100% covered
- [ ] Edge cases tested
- [ ] Error paths tested

**Example feedback:**

```markdown
The `validate_config` function looks good, but I don't see tests for:
- Invalid config format
- Missing required fields
- Type validation

Could you add tests for these error cases?
```

#### Documentation Review

**Check:**

- [ ] README updated if API changed
- [ ] CHANGELOG.md has entry
- [ ] Docstrings added/updated
- [ ] Code comments only where needed
- [ ] AGENTS.md updated if dev process changed

#### Functional Review

**Questions to ask:**

1. Does this solve the stated problem?
2. Is the approach appropriate?
3. Are there edge cases not handled?
4. Is it performant?
5. Is it maintainable?
6. Does it follow existing patterns?

### Requesting Changes

**Be specific and constructive:**

❌ **Bad:**

```markdown
This code is messy.
```

✅ **Good:**

```markdown
This function is doing multiple things. Consider splitting it:
- `load_config()` - Load from file
- `validate_config()` - Validate structure
- `apply_config()` - Apply to application

This would improve testability and maintainability.
```

**Prioritize feedback:**

**P0 (Must fix):**

- Security issues
- Correctness bugs
- Test failures
- Breaking changes

**P1 (Should fix):**

- Code quality issues
- Missing tests
- Documentation gaps
- Performance concerns

**P2 (Nice to have):**

- Style preferences
- Refactoring suggestions
- Future improvements

### Approving Changes

**Before approving:**

- [ ] All CI checks passed
- [ ] Code reviewed thoroughly
- [ ] All concerns addressed
- [ ] Coverage acceptable
- [ ] Documentation updated

**Approval message template:**

```markdown
LGTM! 👍

Nice work on the pause/resume functionality. The tests are comprehensive and coverage looks good.

One minor suggestion for future: Consider extracting the state management to a separate class. But that can be a future refactor.

Approved pending green CI.
```

---

## For Maintainers

### Overview

This manual describes how the current GitHub Actions pipeline works and how to operate it safely.
It is source-verified against:

- `.github/workflows/ci.yml`
- `.github/workflows/codeql.yml`
- `.github/workflows/security-scan.yml`
- `.github/workflows/lockfile-update.yml`
- `.github/workflows/publish.yml`
- `.github/workflows/publish-image.yml`
- `util/check_image_serves.py`
- `.github/workflows/claude.yml`
- `.github/dependabot.yml`
- `pyproject.toml`
- `scripts/check_doc_links.py`

### Pipeline Intent and Architecture

The pipeline enforces three outcomes:

- Code quality and test safety (`pre-commit`, `unit-tests`, `integration-tests`)
- Supply-chain and security hygiene (`security`, lockfile, scheduled scan, CodeQL)
- Operational correctness of artifacts and docs (`build`, `docker-build`, `docs`, `dependency-docs`)

Primary workflow (`ci.yml`) flow:

1. `pre-commit` runs on Python `3.12/3.13/3.14`
2. `unit-tests` runs matrix tests with coverage gate (`--cov-fail-under=80`)
3. `build` runs once on Python `3.14`
4. Parallel validation jobs run:
   - `integration-tests`
   - `security`
   - `dependency-docs`
   - `lockfile-check`
   - `docs`
   - `docker-build`
5. `required-checks` aggregates results and blocks on failures
6. `notify` emits final summary

## Developer Workflow

### 1. Before pushing a branch

```bash
pre-commit run --all-files

cd src
python -m pytest \
  -m "not requires_cascor and not requires_server and not slow" \
  tests/unit/ tests/regression/ \
  --verbose \
  --cov=. \
  --cov-report=term-missing
```

For integration-sensitive changes:

```bash
cd src
python -m pytest \
  -m "integration and not requires_cascor and not requires_server and not slow" \
  tests/integration \
  --verbose
```

### 2. If dependencies changed

`uv pip compile` keeps the pins already in the `-o` file unless you pass `--upgrade`. This command preserves those pins:

```bash
uv pip compile pyproject.toml \
  --extra juniper-data \
  --extra juniper-cascor \
  --extra observability \
  -o requirements.lock
```

Pass `--upgrade` when the goal is to accept newer wheels. That is the command [Dependabot lockfile automation](#runbook-dependabot-lockfile-automation) runs. The compiler reads `pyproject.toml`. A floor that lives only in `conf/requirements_ci.txt` is a separate edit.

### 3. If docs changed

Validate links with CI-equivalent arguments:

```bash
python scripts/check_doc_links.py \
  --exclude templates --exclude history \
  --exclude pull_requests --exclude releases \
  --exclude analysis --exclude fixes --exclude development \
  --exclude CHANGELOG.md \
  --cross-repo skip
```

## Maintainer Runbooks

### Runbook: Dependabot lockfile automation

Dependabot's pip updates and `lockfile-update.yml` write different files. Read both diffs.

**Floor edit.** `.github/dependabot.yml` sets the pip ecosystem `directory` to `/`. Repo-root `requirements.txt` is a symlink to `conf/requirements_ci.txt` (`requirements.txt` → `conf/requirements.txt` → `conf/requirements_ci.txt`). The committed floor bump is therefore `conf/requirements_ci.txt`.
No `ci.yml` job installs that file: since canopy#650 it is `juniper-generate-dep-docs` output, and every lane installs `pyproject.toml` extras. The floor edit alone changes no CI install.
The mdurl floor change (canopy#709) is `mdurl>=0.1` to `mdurl>=0.1.2` in that file.

**Lock compiler.** When the token gate passes, the workflow runs:

```bash
uv pip compile pyproject.toml \
  --extra juniper-data \
  --extra juniper-cascor \
  --extra observability \
  --upgrade \
  -o requirements.lock
```

`--upgrade` is required. Without it, `uv` treats the existing `-o` file as pins and leaves transitive dependencies where they are. The compiler input is `pyproject.toml`, not `conf/requirements_ci.txt`. mdurl is absent from `pyproject.toml` and from `requirements.lock`, so that floor bump does not add an mdurl pin; canopy#709 merged with no lock change.
The same regen can still move other pins. canopy#708, a `python-dotenv` floor bump, merged with `websockets` 17.1 → 17.2 and `zipp` 4.1.0 → 4.1.1 in `requirements.lock`; its floor edit named neither.

**Triggers and commit subjects**

| Event | When it runs | Subject line |
| --- | --- | --- |
| `push` | Branch matches `dependabot/pip/**` | `[dependabot skip] Update requirements.lock` |
| `pull_request` | The PR touches `pyproject.toml`, the head is in this repo, and the head ref does not start with `release/` | `chore(deps): auto-regenerate requirements.lock after pyproject change` |

`[dependabot skip]` lets Dependabot keep rebasing its own branch: a rebase force-pushes over the regen commit, and that push runs this workflow again. Without the tag, Dependabot stops rebasing once another commit lands on its branch (GitHub docs, *Managing pull requests for dependency updates*).
The workflow's own comment, above its commit-message choice in `lockfile-update.yml`, says the same; until juniper-canopy#730 it said the tag keeps Dependabot from rebasing, the reverse of GitHub's documented behaviour.
A regen commit can therefore vanish from a Dependabot PR. canopy#709's branch carried the signed regen `b63f211e` (narwhals 2.26.0 → 2.27.0, websockets 17.1 → 17.2). Dependabot's 2026-10-06 rebase onto canopy#708 dropped it, the regen on the new head committed nothing, and the PR merged with no lock change.
`release/**` is excluded so a version-only `pyproject.toml` edit stays a single-purpose release PR.

**Token gate.** Regen steps run only when `CROSS_REPO_DISPATCH_TOKEN` is non-empty. A Dependabot-triggered run reads the Dependabot secret store, not the Actions store. An empty token with actor `dependabot[bot]` logs a notice and finishes green (`proceed=false`) without writing a lock. Register the same PAT under Settings → Secrets → Dependabot to turn regen back on. An empty token for any other actor fails the job.

Lockfile Freshness stays green across a skipped regen whenever the existing lock still satisfies `pyproject.toml`. That job compiles with `--constraint requirements.lock` and compares pin lines. It fails when a floor in `pyproject.toml` has moved past a pin, not when newer wheels exist on PyPI, and not when only `conf/requirements_ci.txt` changed.

**Signed commit.** The lock commit is the GitHub `createCommitOnBranch` mutation, with `expectedHeadOid` set to the checked-out HEAD. The mutation authenticates as `CROSS_REPO_DISPATCH_TOKEN`, so the new commit re-triggers CI. A local `git commit` on the runner is unsigned, and `required_signatures` would leave the PR unmergeable. If the branch moved after checkout, the mutation fails instead of overwriting the new tip. An unchanged `requirements.lock` produces no commit.

**Empty payload.** The commit step, `Commit updated lockfile (GitHub-signed, via API)`, runs under `set -euo pipefail`. After the unchanged-lock check it encodes the lockfile on a line of its own and refuses an empty result before `jq` or `gh` runs (juniper-canopy#775):

```bash
LOCK_B64=$(base64 -w0 requirements.lock)
if [ -z "${LOCK_B64}" ]; then
  echo "::error::base64 produced an empty payload -- lockfile NOT committed"
  exit 1
fi
```

`base64 -w0` of an empty file prints nothing and exits 0, so `set -e` cannot stop it; the emptiness check does. A `base64` that fails, on a missing `requirements.lock` for example, fails the assignment itself under `set -e`, even if it printed bytes first.
Keep the encode on its own line: as a `jq --arg` value, `"$(base64 ...)"` can fail without tripping `set -e`, and `createCommitOnBranch` would then sign a commit whose `requirements.lock` holds whatever the failed encode printed: nothing, for a missing file. The mutation carries one file addition, `requirements.lock`, whose `contents` are that payload, so the commit holds the lockfile's own bytes.

| The step log shows | What happened | Committed |
| --- | --- | --- |
| `Lockfile already up to date — no commit needed` | `git diff --quiet -- requirements.lock` found no change. The step exits 0 before it encodes. | No |
| `base64 produced an empty payload -- lockfile NOT committed` | The regenerated lockfile encoded to nothing. The step exits 1 before `jq` writes the request body or `gh` runs. | No |
| A `base64` error, such as `base64: requirements.lock: No such file or directory` | `base64` exited non-zero, so the `LOCK_B64` assignment failed under `set -e`. Nothing after it runs. | No |
| `createCommitOnBranch failed — lockfile NOT committed:`, after `gh: <message>`, followed by the GraphQL `errors` | The mutation came back with GraphQL `errors`, for example an `expectedHeadOid` the branch no longer matches. `gh api graphql` exits 1 on such a response; the step captures that exit, prints the errors and exits 1. | No |
| `gh api graphql failed (exit <n>) with no GraphQL errors in the response`, after `gh: HTTP <status>`, `gh: <message> (HTTP <status>)` or a connection error | The request failed at the HTTP level, for example `gh: HTTP 502`, or got no response. The step prints the response body when it is JSON, names the branch to check, and exits 1. On a 401 it adds `CROSS_REPO_DISPATCH_TOKEN is invalid or expired`. | Unknown from the log: check the branch for the lock commit |
| `Signed lockfile commit: <url>` | `createCommitOnBranch` returned the new commit. | Yes |

`gh api graphql` exits 1 both on a GraphQL `errors` array, which its `api` command turns into `gh: <message>`, and on an HTTP failure. The step therefore does not let `set -e` end it at the `gh` line: it captures gh's exit status and stderr, prints gh's message with the `CROSS_REPO_DISPATCH_TOKEN` value masked, then prints its own diagnostic and exits 1.
The `.errors` check also covers a `gh` that exits 0 on an `errors` body, which the CLI does only when it finds no error message to print, for example a single error without a `message`. `src/tests/regression/test_lockfile_regen_empty_payload.py` runs the step against a stub `gh` that fails the way the real one does, and against one that exits 0.

**Review.** Confirm the expected floor is in `conf/requirements_ci.txt`. Treat every other pin in the lock diff as an `--upgrade` of `pyproject.toml`. Recompile locally with the three extras and `--upgrade` before changing those pins by hand.

### Runbook: Scheduled security scan

`security-scan.yml` runs weekly (Monday `06:00 UTC`) and on `workflow_dispatch`:

1. Installs `bandit[sarif]`, `pip-audit`, and the project (`pip install -e ".[dev]"`)
2. Runs Bandit SARIF (`--exit-zero`) and a medium-confidence, medium-severity text scan
3. Runs `pip-audit --desc on --skip-editable`. `--strict` treats the editable install as a package missing from PyPI and fails the job
4. Uploads `reports/security/` artifacts

This workflow does not run gitleaks. The secrets scan is the `ci.yml` `Security Scans` job, below.

Use this runbook after dependency updates to confirm no new vulnerabilities are introduced.

### Runbook: Gitleaks secrets scan

`Security Scans` in `.github/workflows/ci.yml` is the required secrets scan. It runs gitleaks, then Bandit, then pip-audit. Job facts: [Security Scans: Gitleaks](CICD_REFERENCE.md#security-scans-gitleaks).

**Step.** SHA-pinned `gitleaks/gitleaks-action`, on `push` and `workflow_dispatch`. The version record is the `# v3.0.0` comment on that `uses:` line. `GITLEAKS_VERSION` is `8.24.3`, the engine that action tag installs by default. Stating it in the step is what keeps a later action SHA from changing the engine, and from splitting it between pushes and pull requests.
`src/tests/regression/test_gitleaks_config.py` and `src/tests/regression/test_gitleaks_pr_scan.py` assert the env value. The step passes no `fail` input: the action declares no inputs. The action exits non-zero when it reports a leak, and that fails the job. A pull request is scanned by the two steps described under **Pull requests** below.

**Config.** `.gitleaks.toml` and `.gitleaksignore` live at the repo root. The action passes no `--config`, so both are auto-discovered. `GITLEAKS_CONFIG` or `GITLEAKS_CONFIG_TOML`, when set, outranks the file in the working tree.

`[extend]` with `useDefault = true` loads gitleaks' built-in ruleset. A v8 config that omits that table loads only the file's own `[[rules]]`. This file's only rule entry merges an allowlist into the built-in `generic-api-key` rule and has no `regex` or `path` of its own.
Without `[extend]`, gitleaks 8.24.3 therefore refuses the config (`Failed to load config`: `generic-api-key: both |regex| and |path| are empty`) and exits 1, and the Gitleaks step fails with `Unexpected exit code [1]`.
The silent pass needs the `[[rules]]` entry gone as well: a file with neither loads zero rules and exits 0 on every `push`, `pull_request`, and `workflow_dispatch`. That was the file until 2026-10-25, which held only an `[allowlist]` (the same empty-ruleset defect as juniper-ml#2203). Leave the table in place.

gitleaks 8.24.3 does not read a top-level `[[allowlists]]` table or a `targetRules` key. The loader drops both and prints nothing. The global `[allowlist]` is OR-only: `condition` is not read there, so a path in that table skips every rule for the file.

**Scope.** The job checks out with `fetch-depth: 0`.

| Event | What the job does |
| --- | --- |
| `push` | The action scans `--no-merges --first-parent <first>^..<last>` over the push payload's commits (`-1` when it holds one) |
| `pull_request` | The action is skipped. `Install Gitleaks (pull request)` and `Run Gitleaks over the pull request (Secrets Detection)` scan every commit in the event's `base..head`, below |
| `workflow_dispatch` | The action passes no `--log-opts`, so it scans every commit reachable from every branch and tag in that checkout |
| `repository_dispatch` | No scan. The action's `if` keeps it from running (gitleaks-action errors on that event before it scans), and the two pull-request steps run on `pull_request` only |

**Pull requests.** gitleaks-action v3.0.0 lists a pull request's commits with one unpaginated request (30 per page, oldest first) and scans `--no-merges --first-parent <first>^..<last>` across that page. It never reached commit 31, and, at any length, its first-parent walk dropped every commit a merge brought into the branch.
Here that second loss was real: #634 (7 commits, 2 of them merges) logged `4 commits scanned.` and never reached `ec676ae6`, one of its 5 own non-merge commits.
Of the 802 pull requests before this change (#1 to #820, read on 2026-11-15), seven lost one or more of their own commits that way, twelve commits in all: #118, #124, #125 and #127 in April 2026, before this repository had a `.gitleaks.toml`, so under the built-in rules, and #269, #605 and #634 while the file loaded zero rules (2026-05-01 to 2026-10-25).
None had more than 22 commits, so the 30-commit cap never applied. A scan of every commit on `main` with engine 8.24.3 and this repository's config, run on 2026-11-15, found no leaks; ten of the twelve commits are on `main`. The fix is juniper-data#530's, ported:

- `Install Gitleaks (pull request)` downloads the same 8.24.3 release tarball, checks it with `sha256sum --check --strict` against `GITLEAKS_SHA256` before unpacking it, and puts the binary on `PATH`, where the self-test finds it too. Nothing is piped into a shell.
- `Run Gitleaks over the pull request (Secrets Detection)` refuses a base or head SHA that is not a commit in the checkout, logs `Scanning N commit(s) in <base>..<head>; the pull request reports M.` (with a `::warning` when they differ), and refuses a range that holds an octopus merge, for which git prints no `--remerge-diff` patch.
  It then runs the action's detect flags with `--log-opts=--remerge-diff <base>..<head>`: every commit in the range, and what each two-parent merge commit changed itself (a conflict resolution, a file added during the merge), which no pull-request scan saw before. A clean merge prints nothing, so merging `main` into a pull request does not scan `main`'s side again.
- The engine runs `git` through a filter that deletes the lines that start with `remerge` and a space (the notes `--remerge-diff` writes into a merge's file headers).
  Without it, gitleaks 8.24.3's patch parser named a finding in a conflicted file `b/<path>`, and a note that held the word `commit` (a conflict in `.pre-commit-config.yaml`, or a parent subject such as `chore: pre-commit autoupdate`) cost that merge's findings their SHA, so no commit-scoped `.gitleaksignore` entry could match them. The one case the filter cannot help is a conflicted path that holds a newline.
- A leak fails the step with 1; any other engine exit fails it with that code. The report is `reports/security/gitleaks.sarif`, uploaded in the `security-reports` artifact under `if: always()`, so a failed scan still uploads it. A pull request no longer uploads the action's `gitleaks-results.sarif` artifact. The job summary carries `N commit(s) scanned in <base>..<head>; gitleaks exited R.`, not the action's findings table; the redacted findings and their `Fingerprint:` lines are in the step log.
- A finding in a merge commit's own changes is reported under the merge's SHA. A known value inside a conflict region can surface once more that way, and then needs a `.gitleaksignore` entry for that merge commit (its `Fingerprint:` line).
- A pull request can still edit its own `.gitleaks.toml` and `.gitleaksignore`, which the scan reads from the merge checkout, as the action did.

**Known limit: force-pushes.** A commit that a force-push removes from a pull request's branch is scanned only by a run that started while the branch still held it, and `cancel-in-progress` cancels that run when the force-push lands before its scan step. The action had the same gap. juniper-data#536 tracks that gap.

**Allowlists.**

Global `[allowlist].paths` matches `conf/.*\.lock` and `notes/mcp/.*`. Each match skips every rule for those files.

Conda lines of the form `<package>=<version>=<build>` are rewritten under a new commit on every environment refresh, so a `.gitleaksignore` entry cannot name that commit ahead of time. They are an AND-scoped allowlist on `generic-api-key` alone. A finding is dropped only when both of these hold:

- The path ends in `conf/conda_environment*.yaml` or `conf/conda_environment*.yml`, or the file is `conf/requirements-conda.txt`.
- The captured secret is `<version>=<build>` and the build string is `h<7 hex>_<n>`, `pyh<7 hex>_<n>`, or `py<NNN>h<7 hex>_<n>`.

The same line in any other file still fires. A value of any other shape in a conda file still fires. Every other rule, including `github-pat`, still fires inside those files. The `[[rules]]` entry carries id `generic-api-key` and no `regex` key, which is how gitleaks merges the allowlist into the default rule instead of replacing it.

**Ignore file.** Each `.gitleaksignore` entry is `<40-hex commit>:<file>:<rule>:<line>`. The nearest non-entry line above a group is a comment that names the class. A file-scoped entry (`<file>:<rule>:<line>`) would also hide a later secret written at that line. The regression test rejects that shape, a duplicate, and an entry with no class comment above it.

**Self-test.** After pip-audit, on every event except `repository_dispatch`, the step `Gitleaks config and pull-request scan self-test (real engine)` installs pytest and PyYAML (after the audit, so they are not part of the audited set) and runs:

```bash
python -m pytest --noconftest -p no:cacheprovider -o addopts="" \
  -W "ignore::pytest.PytestConfigWarning" \
  src/tests/regression/test_gitleaks_config.py \
  src/tests/regression/test_gitleaks_pr_scan.py -v
```

with `GITLEAKS_PARITY_REQUIRED=1` (in the workflow it is one line). `--noconftest` keeps the job off `src/tests/conftest.py`. The unit lane runs the same two files, and their real-engine cases skip when no `gitleaks` binary is on `PATH` (`GITLEAKS_BIN` overrides that lookup). In `Security Scans` a missing binary fails the job: a check that did not run is not a pass.
The real-engine cases assemble tokens at runtime. In `test_gitleaks_config.py` the built-in `github-pat` rule must fire through the auto-discovered config.
In `test_gitleaks_pr_scan.py` the pull-request scan step's own shell, run in scratch repositories that carry this repository's `.gitleaks.toml` and `.gitleaksignore`, must find a token in the 35th commit of a 35-commit range, one a merge brought in and one that only a merge commit holds, and must pass a clean range and a clean merge of the base branch.
Its other cases pin the wiring: both engine versions, the digest line, each step's `if:`, the event set, the step order, `fetch-depth: 0`, the self-test's whole command, and what keeps a failure blocking (the job's name, no `if` or `continue-on-error` on the job or on the three steps, the report upload after the scan).
`util/ad-hoc/2026-11-14_verify_gitleaks_pr_scan_tests_are_not_vacuous.py` is the mutation check that shows those cases can fail; CI does not run it.

**Local run.** Use engine 8.24.3 so the allowlist behavior matches CI. From the repo root:

```bash
gitleaks git --redact
gitleaks dir --redact .
```

`gitleaks git` scans committed history. `gitleaks dir` scans the working tree, including gitignored files. Both auto-discover the two files at the repo root. To scan a branch the way a pull request is scanned, merge commits' own changes included: `gitleaks git --redact --log-opts="--remerge-diff origin/main..HEAD"` (without the CI step's `git` filter, so a finding under a conflict note can come back as `b/<path>`).

**Reading a failure**

- The log names a rule, a file, and a line. Treat the finding as a secret until it is classified. A historical false positive is one commit-scoped line in `.gitleaksignore`, under a comment that names its class.
- A conda refresh fails `generic-api-key` on a `<version>=<build>` line when the build string misses the allowlist regex. Extend that regex on the `generic-api-key` rule. A new global `[allowlist].paths` entry would skip every rule in the file.
- `test_config_extends_the_default_ruleset` fails when `[extend] useDefault = true` is missing. The Gitleaks step in the same run then fails too (`Failed to load config`), because the `generic-api-key` entry has nothing to extend. A green Gitleaks step beside that failure means the `[[rules]]` entry was removed as well, and the step ran with zero rules.
- A green `repository_dispatch` run did not execute this step.
- On a pull request, `sha256sum: WARNING: 1 computed checksum did NOT match` in `Install Gitleaks (pull request)` means the downloaded tarball is not the pinned release asset. Do not change `GITLEAKS_SHA256` to make it pass: a version bump moves `GITLEAKS_VERSION` on both steps and the digest together, from the release's own checksums file.
- `'<sha>' is not a commit in this checkout, so the pull request cannot be scanned` means an event SHA did not resolve in the `fetch-depth: 0` checkout. Re-run the job; if it repeats, check that the checkout still fetches every commit.
- `<base>..<head> holds N octopus merge(s)` means the range holds a merge of three or more parents, whose own changes `--remerge-diff` cannot show. Replace it with two-parent merges.

### Runbook: CodeQL analysis

`codeql.yml` is the fleet Python SAST workflow. It is **standalone** (not a `ci.yml` job). The GitHub check name is **`Analyze (python)`** — that context is a required status check on `main`.

**Triggers**

- `push` to `main` / `develop`
- `pull_request` targeting `main`
- Weekly Monday `06:00 UTC` (same window as `security-scan.yml`)

**What it runs**

1. `github/codeql-action/init` with `languages: python` and `queries: +security-and-quality`
2. `github/codeql-action/autobuild`
3. `github/codeql-action/analyze` with `category: /language:python`

Queries are set in the workflow. This repo does **not** ship `.github/codeql-config.yml` and does not pass `config-file`.

**SHA pins and the Dependabot `codeql-action` group**

Every `github/codeql-action/*` use is SHA-pinned with a `# v4.x.y` comment:

- `codeql.yml`: `init`, `autobuild`, `analyze`
- `ci.yml` job `Security Scans`: `upload-sarif` for Bandit SARIF (`reports/security/bandit.sarif`)

`.github/dependabot.yml` groups `github/codeql-action*` as `codeql-action`. One Dependabot PR therefore updates **both** files (four action uses). Do not land only one file, and do not retarget pins to floating `@v2` / `@v4` tags.

**Two merge layers**

1. Required check `Analyze (python)` must succeed.
2. The `juniper-canopy-rules` code-scanning rule blocks on CodeQL **errors** and **high-or-higher** security alerts.

Review findings at GitHub Security → Code scanning. The `ci.yml` `Quality Gate` job does not include this workflow.

**Constraints**

- Workflow permissions: `actions: read`, `contents: read`, `security-events: write`.
- Language matrix is Python only.
- `ci.yml` `upload-sarif` is `continue-on-error` on every event except a pull request. On a PR a failed Bandit SARIF upload fails `Security Scans`, a required check, with the cause in the step log. No ruleset requires the `Bandit` check that code scanning creates from the upload, so before this a failed upload was silent (juniper-canopy#780). On pushes and dispatches a failed upload still does not fail `Security Scans`. A failed CodeQL analyze step **does** fail `Analyze (python)`.

### Runbook: AGENTS.md date check

`.github/workflows/agents-md-touch-up.yml` (workflow name `AGENTS.md Date Check`) runs when a pull request is opened, reopened, or synchronized and the change includes `AGENTS.md`. The job id is `verify-date`. The check name is `Verify AGENTS.md Last Updated`. Permissions are `contents: read`, so fork pull requests run it. The job creates no commit. Concurrency group `agents-md-date-check-<pull request number>` cancels an in-progress run for that pull request.

Checkout is SHA-pinned `actions/checkout` with the `# v7.0.1` comment, `ref` set to the pull request head, and `fetch-depth: 0` so the three-dot diff can see the base. Leave the SHA in the workflow. The version record is the comment.

The step takes the first line matching `**Last Updated**:` (the colon sits against the closing bold markers) and compares the value with today's UTC date from `date -u +%Y-%m-%d`.

| Header state | Result |
| --- | --- |
| No matching line | `::warning::`, exit 0 |
| Value is not `YYYY-MM-DD` | `::error::`, exit 1 |
| Value is after today UTC | `::error::`, exit 1 |
| Value equals today UTC | exit 0, including when this pull request's diff does not touch the line |
| `git diff <base sha>...HEAD -- AGENTS.md` adds a line `+**Last Updated**:` | exit 0, when the value is a `YYYY-MM-DD` date that is not in the future |
| Anything else | `::error::` quoting the current value and the line to write, exit 1 |

`<base sha>` is `github.event.pull_request.base.sha`. The failure text is:

```text
**Last Updated**: <today UTC>
```

A pull request opened on Monday stays green on a Thursday re-run when that added line is still in the three-dot diff. Requiring the value to equal the day CI runs would fail that re-run. A changed line whose date is in the past still passes. A future date fails even when the line changed. String comparison is valid because the date is zero-padded ISO.

The step comment above `juniper-lint-agents-md-header` in `.github/workflows/ci.yml`, and the module docstring of `juniper_ci_tools.lint_agents_md_header` in `juniper-ci-tools` 0.9.1, still say this workflow auto-bumps the date and pushes. The live `run` block verifies and exits.
The workflow header records why the rewriter was removed: a runner `git commit` is unsigned, and `required_signatures` rejects it (juniper-ml#1099); a `[skip ci]` head then left every required check at "expected" (juniper-cascor#515). Follow the `run` block.

The workflow header names `tests/test_agents_md_header_schema.py` and `tests/test_agents_md_version_drift.py`. Those paths are absent from this tree. Shape and package version are the `Documentation Links` job (`ci.yml` job `docs`), which installs `juniper-ci-tools>=0.9.0,<0.12.0` and runs both console scripts with no arguments on every CI run, including pull requests that do not touch `AGENTS.md`. The behavior below is `juniper-ci-tools` 0.9.1, the wheel the range of that time (`<0.10.0`) resolved to on 2026-11-04.

`juniper-lint-agents-md-header` reads the header as everything before the first line that is `---` or that starts an H2 heading (`##` followed by a space). It exits 0 when that block contains `Project`, `Repository`, `Author`, `License`, `Version`, and `Last Updated` in that relative order, each with a non-empty value, and `Last Updated` matches `YYYY-MM-DD`. Extra bullets may sit between the six.
It exits 1 when a required field is missing, empty, out of that order, or the date is not `YYYY-MM-DD`. It exits 2 when it cannot find a directory that holds both `AGENTS.md` and `.github/`, or when `AGENTS.md` is missing.

`juniper-lint-agents-md-version` exits 0 when the single whole-file line `**Version**: <token>` equals `pyproject.toml` `[project].version`. A file with no such line prints `SKIP` and exits 0 (the tool treats that as an opt-out). The header lint still fails that file, because `Version` is one of the six required fields.
Two or more `**Version**:` lines, a missing `[project].version`, or a missing file exit 2. Differing versions exit 1. The drift line tells you to bump `AGENTS.md` in the same pull request as the `pyproject.toml` version bump.

When you edit `AGENTS.md`, set the date line to today's UTC date in the form the error prints, and keep `**Version**:` equal to `[project].version`. Reproduce the two lints locally with the same install range:

```bash
python -m pip install "juniper-ci-tools>=0.9.0,<0.12.0"
juniper-lint-agents-md-header
juniper-lint-agents-md-version
```

The date check has no local console script. It is the workflow step.

### Runbook: Release publishing

`publish.yml` is release-triggered (`release: published`, a `v*` tag) and uses OIDC. It builds once, and both publish jobs upload that one artifact (`dist/` and `SHA256SUMS`), so PyPI receives exactly the files TestPyPI took, whose wheel the install check installed:

1. Build and `twine check`, then the import smoke test, once; `SHA256SUMS` records the files
2. Publish to TestPyPI (`environment: testpypi`); TestPyPI's JSON must then list exactly those files and sha256
3. Verify installation from TestPyPI, in a job of its own (`Verify the TestPyPI install`); the import runs from `$RUNNER_TEMP`, outside any checkout, so it loads the installed wheel
4. Publish to PyPI (`environment: pypi`), once both TestPyPI jobs passed, after TestPyPI's JSON is checked again; PyPI's JSON is checked after the upload

Do not bypass TestPyPI stage; production publish is intentionally downstream. The contract: [`CICD_REFERENCE.md` § `publish.yml`](CICD_REFERENCE.md#publishyml), and juniper-cascor's [One Artifact, Checked Against TestPyPI](https://github.com/pcalnon/juniper-cascor/blob/main/docs/ci_cd/MANUAL.md#one-artifact-checked-against-testpypi), whose template steps this workflow copies verbatim.

The install check runs in a job of its own (ruling 2 of 2026-11-16). `Verify the TestPyPI install` needs `Publish to TestPyPI`, and `Publish to PyPI` needs both. It runs the package TestPyPI serves, so it holds `contents: read` alone, with no environment and no `id-token`: nothing it runs can mint a credential, and the job that can, `Publish to TestPyPI`, runs only the template steps and the upload.
It reads the version from a sparse checkout of `pyproject.toml` that keeps no credential (`persist-credentials: false`), and installs and imports from `$RUNNER_TEMP`. It waits 30 s, then makes 5 tries, 10 s apart, because TestPyPI's simple index can lag behind its JSON; after the fifth failed try it stops with `… is not installable from TestPyPI after 5 tries (index lag?): Re-run failed jobs; a real failure repeats`.
Its name holds `TestPyPI`, so juniper-ml's release-train ceremony reads its failure as `HALT_TESTPYPI`.

A release that did not reach PyPI follows the Overtoad's ladder (ruling of 2026-11-15), in this order. Every rung publishes the files TestPyPI took, or nothing ([juniper-cascor's manual](https://github.com/pcalnon/juniper-cascor/blob/main/docs/ci_cd/MANUAL.md#recovering-a-release-that-did-not-reach-pypi)):

1. Republish TestPyPI's files: dispatch this workflow from the release's tag.

   ```bash
   gh workflow run publish.yml --repo pcalnon/juniper-canopy --ref v<version> -f republish_from_testpypi=true
   ```

   Only `Republish the tested files (dispatch only)` runs. It waits at the `pypi` gate like the release run (a fresh approval, then the 5-minute timer). Its first step then refuses unless the tag's newest release run of `publish.yml` exists and both its TestPyPI jobs, `Publish to TestPyPI` and `Verify the TestPyPI install`, concluded success in their latest attempt (ruling 1 of 2026-11-16).
   Then it builds nothing, downloads the version's files from TestPyPI, checks each file's bytes against TestPyPI's JSON and, while the release run's artifact exists (90 days), against its `SHA256SUMS`, uploads them, and checks PyPI's JSON. Once that artifact has expired, TestPyPI's JSON is the only record: the job takes every file TestPyPI lists for the version.
   Both publish environments admit tags only, so dispatch from the tag, never a branch. The job reads the version from the tag after `PUBLISH_TAG_PREFIX` (`v`): a tag that is not `v` followed by the exact version cannot be republished, and the job fails without publishing.
2. If that fails, within 30 days of the release run: **Re-run failed jobs** on the release run. The re-run reuses the run's artifact and waits at the gate again. GitHub refuses a re-run after 30 days.
3. Otherwise, cut a new patch version.

When rung 1 refuses, or a check of the release run failed:

- **A TestPyPI job failed on index lag** (a JSON check gave up, or the install check stopped with `… is not installable from TestPyPI after 5 tries (index lag?)`): within 30 days, **Re-run failed jobs** on the release run. It runs the failed job and those after it again: a re-run `Publish to TestPyPI` uploads the same bytes from the run's artifact, which TestPyPI accepts (HTTP 200 for a byte-identical file), and repeats its JSON check, and the install check then runs again.
  Once both pass, the PyPI job waits at the gate as usual, and rung 1 has a release run to accept.
- **The install check failed for real** (the package does not install or import, and a re-run fails the same way): fix the package and cut a new patch version. If unsure, re-run the failed jobs first: index lag passes on a re-run, and a real failure repeats. Neither a re-run nor a same-version re-cut can fix a real failure, because the index refuses new bytes under a file name it already holds.
- **A Release that was re-cut**: never delete a Release and publish it again to retry. The re-cut starts a new release run, which builds again; once TestPyPI holds the version it refuses that run's files, and the failed run is then the tag's newest, so rung 1 refuses the tag for good. The next rung applies: "Re-run failed jobs" on the original release run, within 30 days of it; then a new patch version.
- **`Verify TestPyPI serves exactly these files` failed**, because TestPyPI holds other files for this version: do not publish them. The run stopped before the install check and the PyPI upload, so rung 1 refuses the version. Find which upload put the other files there, and cut a new patch version.
- **`Verify PyPI serves exactly these files` gave up waiting** (PyPI's JSON did not list the files within its bound): index lag. The files are already on PyPI, since the step runs after the upload. Within 30 days, "Re-run failed jobs" on the release run: the PyPI job uploads the same bytes again, which PyPI accepts, and repeats the check (a fresh `pypi` approval, then the 5-minute timer).
  `Verify TestPyPI still serves exactly these files` giving up, before the upload, takes the same re-run; nothing reached PyPI.
- **`Verify PyPI serves exactly these files` found a mismatch** (PyPI lists a file this run did not build, or another sha256): the files are on PyPI. Compare PyPI's JSON for the version with TestPyPI's and find which upload put the other file there; only a new patch version ships tested files under a clean version.

Each rung acts on the workflow file as of the tag: a tag cut before juniper-canopy#823 (2026-11-16) has no rung 1, and one cut before the port of juniper-cascor#777 runs rung 1 without the check of the release run's TestPyPI jobs.

Never use "Re-run all jobs" on a publish run, nor `gh run rerun <id>` without `--failed`. download-artifact takes the newest artifact of a name, so a rebuild would become the files every later job uploads; the build job's `Reuse an earlier attempt's artifact` step skips such a rebuild, but a tag cut before juniper-canopy#823 lacks the step. That older workflow also uploads to TestPyPI with `skip-existing: true`, so there the rebuild passes unnoticed: TestPyPI keeps its files, and PyPI receives the rebuild.

### Runbook: Container image serve and version

`publish-image.yml` is the GHCR image workflow. The package publish above does not build this image. Contract and flags: [Serve and version gate](CICD_REFERENCE.md#serve-and-version-gate).

When it runs:

1. A `v*` release, or a manual dispatch with `push: true`, builds `linux/amd64` and `linux/arm64` on native runners and pushes each arch by digest.
2. `util/check_image_serves.py` starts that digest with the image `CMD` and requires `GET /v1/health` on port 8050 inside the container, plus one version on three surfaces: installed `juniper-canopy` metadata, `juniper_canopy.__version__`, and the health body's `version` field.
3. On a release that version is the tag with the leading `v` removed, and it must equal `pyproject.toml` `project.version` or the step stops before the script.
4. The digest is exported only after the check passes. The `merge` job then writes `X.Y.Z`, `X.Y`, and `latest`. A failed arch uploads no digest, so no tag is written.

A pull request runs the same check only when a path in the workflow filter changes, against the local tag `canopy-smoke:<arch>`, and pushes nothing. The expected version on that arm is `project.version`.

Reading a failure:

- `installed metadata version … != expected` or `__version__ … != metadata`: the image's package version and the tag (or `pyproject.toml` on a PR) disagree. Fix the version source that is wrong, then rebuild. An import-only smoke test stays green in this case.
- `liveness answered …, not 200` or the container exited: `/v1/health` did not come up within 120 seconds. The step prints the last log lines. The image binds `127.0.0.1`, so check the in-container probe, not a host-published port.
- `release vX.Y.Z names X.Y.Z, but pyproject.toml says …`: the tag and `project.version` disagree. Retag or fix `pyproject.toml` before publishing. The script has not run yet.

The image is built with demo mode off and `CASCOR_SERVICE_URL=http://juniper-cascor:8200`. When that host does not answer, startup falls back to demo mode so `/v1/health` can still return 200. The gate does not require a live CasCor, and it does not call `/v1/health/ready`.

## Quality Gates and Merge Criteria

The `ci.yml` `Quality Gate` job is necessary but not sufficient.
The `juniper-canopy-rules` ruleset also requires standalone checks, including `Analyze (python)` (CodeQL), `Sequence Safety`, and `Guard PR base branch`.

`ci.yml` `required-checks` enforces:

- Must succeed:
  - `pre-commit`
  - `unit-tests`
  - `lockfile-check`
- Must not fail:
  - `integration-tests` (allowed skipped outside configured refs)
  - `security`
  - `docs`
  - `dependency-docs` (skipped acceptable, failure not)
  - `docker-build` (skipped acceptable, failure not)

### Flaky Test Management

**Identify flaky tests:**

```bash
# Run test multiple times
for i in {1..10}; do
    pytest tests/unit/test_suspected_flaky.py -v || echo "FAIL $i"
done
```

**Common causes:**

1. **Timing/race conditions:**

   ```python
   # Bad
   time.sleep(0.1)
   assert condition

   # Good
   for i in range(50):  # 5 seconds total
       if condition:
           break
       time.sleep(0.1)
   else:
       assert False, "Timeout waiting for condition"
   ```

2. **Shared state:**

   ```python
   # Bad: Tests depend on execution order

   # Good: Each test independent
   def test_feature(reset_singleton):
       # Fixture resets state
   ```

3. **External dependencies:**

   ```python
   # Bad: Depends on network
   response = requests.get("https://api.example.com")

   # Good: Mock external calls
   @patch('requests.get')
   def test_api_call(mock_get):
       mock_get.return_value.json.return_value = {...}
   ```

### Managing Codecov

#### Setup and Configuration

**File:** `.codecov.yml`

```yaml
coverage:
  precision: 2
  round: down
  range: 70..100

  status:
    project:
      default:
        target: 80%
        threshold: 5%
    patch:
      default:
        target: 60%
        threshold: 10%
```

#### Understanding Codecov Reports

**PR Comment:**

```markdown
## Codecov Report

Coverage: 73.45% (+0.23%)
Files Changed: 3
Lines Changed: +45 / -12

| File                 | Coverage | Δ     |
| -------------------- | -------- | ----- |
| config_manager.py    | 93.2%    | +2.1% |
| demo_mode.py         | 84.5%    | -1.2% |
| websocket_manager.py | 78.3%    | +0.5% |
```

**Interpreting:**

- **Overall coverage:** 73.45% (up from 73.22%)
- **Δ** (delta): Change from base branch
- **Green:** Coverage increased
- **Red:** Coverage decreased

#### Troubleshooting Codecov

##### Upload refused, job still green

The live step is `Upload Coverage to Codecov` on `ci.yml` job `unit-tests` (juniper-canopy#779, Overtoad ruling 2026-10-29). It is SHA-pinned `codecov/codecov-action`. The version record is the `# v7.1.1` comment on that `uses:` line. The step does not copy a tag into `uses:`.

| Input | Value |
| ----- | ----- |
| `if` | `always()` |
| `token` | `${{ secrets.CODECOV_TOKEN }}`, an Actions repository secret |
| `files` | `reports/coverage.xml` |
| `flags` | `unittests` |
| `fail_ci_if_error` | `false` |

Without the token, Codecov refuses the upload and the step log says `Token required - not valid tokenless upload`. The check stays green because `fail_ci_if_error` is false. A green `Unit Tests + Coverage` check is not proof the report was accepted. Read that step's log.

Both secret stores hold `CODECOV_TOKEN`: the Actions store, and since 2026-11-04 the Dependabot store, which a Dependabot pull request reads.
A refused upload on a pull request from a branch of this repository, Dependabot's included, is therefore a token problem to investigate, not an expected refusal. A pull request from a fork gets no secrets, so its upload is tokenless by design.
Leave `fail_ci_if_error` false: coverage is gated inside the job by `--cov-fail-under`, and the upload only reports it, so a Codecov outage should not turn a required check red.

Job facts: [Coverage gate](CICD_REFERENCE.md#coverage-gate). The secret is listed in [Required secrets](CICD_ENVIRONMENT_SETUP.md#required-secrets).

##### Coverage report missing files

```yaml
# Check .codecov.yml ignore section
ignore:
  - src/tests/**  # Are you ignoring too much?
```

---

## Workflow Deep Dive

### Lint Stage

**Purpose:** Enforce code quality standards

**Tools:**

1. **Black** - Code formatting
2. **isort** - Import sorting
3. **Flake8** - Linting
4. **MyPy** - Type checking (optional)

**Duration:** ~2 minutes

**Failure conditions:**

- Syntax errors
- Undefined names
- Critical code smells

**Note:** Style warnings don't fail build

### Test Stage

**Purpose:** Run test suite across Python versions

**Matrix:**

```yaml
python-version: ["3.11", "3.12", "3.13"]
```

**For each version:**

1. Set up Conda environment
2. Install dependencies
3. Run pytest with coverage
4. Generate reports (XML, HTML, JUnit)
5. Upload to Codecov
6. Upload artifacts
7. Check coverage threshold

**Duration:** ~8 minutes per version

**Failure conditions:**

- Any test fails
- Coverage <60%
- Collection errors

### Build Stage

**Purpose:** Verify project can be packaged

**Steps:**

1. Verify project structure
2. Check Python syntax
3. Generate build metadata

**Duration:** ~2 minutes

**Failure conditions:**

- Syntax errors
- Missing critical files

### Integration Stage

**Purpose:** Test component interactions

**When:** Pull requests only

**Steps:**

1. Run integration tests (`tests/integration/`)
2. Skip external dependencies (`-m "not requires_cascor"`)

**Duration:** ~5 minutes

**Failure conditions:**

- Integration test failures

### Quality Gate Stage

**Purpose:** Aggregate results and enforce standards

**Checks:**

```python
if test_result == "failure":
    fail("Tests failed")
elif build_result == "failure":
    fail("Build failed")
elif lint_result == "failure":
    warn("Linting failed")
else:
    pass("Quality gate passed")
```

**Duration:** ~30 seconds

### Notify Stage

**Purpose:** Report final status

**Information logged:**

- Workflow name
- Branch
- Commit SHA
- Actor (who triggered)
- Final status

**Duration:** ~10 seconds

---

## Quality Gates and Metrics

### Coverage Metrics

**Overall coverage:**

```bash
Current:  73%
Target:   80%
Minimum:  60%
```

**By module:**

| Module            | Current | Target | Status     |
| ----------------- | ------- | ------ | ---------- |
| config_manager    | 93%     | 100%   | ⚠️ Close   |
| demo_mode         | 84%     | 100%   | ⚠️ Close   |
| websocket_manager | 78%     | 100%   | ❌ Gap     |
| dashboard_manager | 84%     | 60%    | ✅ Exceeds |
| metrics_panel     | 94%     | 60%    | ✅ Exceeds |

### Test Metrics

**Test counts:**

```bash
Total:        170 tests
Unit:         120 tests (71%)
Integration:   40 tests (23%)
Performance:   10 tests (6%)
```

**Pass rate:**

```bash
Required:     100%
Current:      100%
Status:       ✅ Pass
```

### Performance Metrics

**Build times:**

```bash
Lint:         2 min
Test (3.11):  8 min
Test (3.12):  8 min
Test (3.13):  8 min
Build:        2 min
Integration:  5 min
Total:        ~15 min (with parallelization)
```

**Targets:**

- Total build: <20 min
- Individual job: <10 min
- Critical path: <15 min

---

## Debugging Failed Builds

### Systematic Debugging Process

**1. Identify failure type:**

```bash
✓ Lint
✗ Test Suite (Python 3.13)
✓ Build
✓ Integration
✗ Quality Gate
```

**2. Examine failed job:**

- Click on failed job
- Expand failed step
- Read error message

**3. Reproduce locally:**

```bash
# Match CI environment
conda create -n debug-ci python=3.13
conda activate debug-ci
pip install -r conf/requirements.txt

# Run failing test
cd src
pytest tests/unit/test_failing.py -vv
```

**4. Debug with more verbosity:**

```bash
# Maximum verbosity
pytest tests/ -vv -s --tb=long

# Drop into debugger on failure
pytest tests/ --pdb

# Show local variables
pytest tests/ --showlocals
```

**5. Fix and verify:**

```bash
# Fix code
vim src/module.py

# Verify fix
pytest tests/unit/test_module.py -v

# Run full suite
pytest tests/ -v
```

**6. Push fix:**

```bash
git add src/module.py
git commit -m "fix: Resolve test failure in module"
git push
```

### Common Failure Patterns

#### Pattern 1: Import Error

**Symptom:**

```bash
ERROR: ModuleNotFoundError: No module named 'uvicorn'
```

**Causes:**

1. Missing from `requirements.txt`
2. Conda environment not activated
3. Typo in import statement

**Fix:**

```bash
# Add to requirements.txt
echo "uvicorn>=0.20.0" >> conf/requirements.txt

# Verify locally
pip install -r conf/requirements.txt
pytest tests/ -v
```

#### Pattern 2: Fixture Not Found

**Symptom:**

```bash
ERROR: fixture 'mock_config_file' not found
```

**Causes:**

1. `conftest.py` not in correct location
2. Fixture name typo
3. Pytest not discovering fixtures

**Fix:**

```bash
# Ensure conftest.py at tests root
ls src/tests/conftest.py

# Check fixture definition
grep "def mock_config_file" src/tests/conftest.py
```

#### Pattern 3: Assertion Failure

**Symptom:**

```bash
FAILED tests/unit/test_demo_mode.py::test_metrics
AssertionError: assert {'epoch': 1} == {'epoch': 0}
```

**Causes:**

1. Logic bug
2. Test assumption wrong
3. Race condition
4. State not reset

**Fix:**

```python
# Debug test
def test_metrics():
    demo = DemoMode()
    demo.start()

    # Add debug output
    state = demo.get_current_state()
    print(f"State: {state}")  # Use -s flag to see

    assert state['epoch'] == 0
```

#### Pattern 4: Coverage Too Low

**Symptom:**

```bash
ERROR: Coverage is critically low: 55% (minimum: 60%)
```

**Causes:**

1. New code without tests
2. Tests deleted
3. Dead code added

**Fix:**

```bash
# Generate coverage report
cd src
pytest tests/ --cov=. --cov-report=html

# View report
open ../reports/coverage/index.html

# Add tests for uncovered code
vim tests/unit/test_new_feature.py
```

#### Pattern 5: Documentation Link Validation Failure

**Symptom:**

```bash
FOUND 1 broken link(s) in 1 file(s):
docs/xyz.md:42: broken anchor #missing-heading (heading not found)
```

**Causes:**

1. Heading anchor does not match markdown heading slug generation
2. Link target points to a moved/deleted file
3. Link uses absolute paths or unsafe traversal patterns
4. CI runner uses `--cross-repo skip`, masking sibling-repo checks you expected

**Fix:**

```bash
# Run exactly what CI runs
python scripts/check_doc_links.py \
  --exclude templates --exclude history \
  --exclude pull_requests --exclude releases \
  --exclude analysis --exclude fixes --exclude development \
  --exclude CHANGELOG.md \
  --cross-repo skip

# Optional strict mode for local ecosystem checkouts
python scripts/check_doc_links.py --cross-repo check
```

---

## Performance Optimization

### Current Performance

**Baseline:**

```bash
Lint:         2 min
Test Matrix:  24 min (8 min × 3 versions)
Build:        2 min
Integration:  5 min
Total:        33 min sequential
              15 min parallel (current)
```

### Optimization Strategies

#### 1. Dependency Caching

**Before:** Install dependencies every run (~2 min)

**After:** Cache dependencies (~30 sec)

```yaml
- name: Cache pip packages
  uses: actions/cache@668228422ae6a00e4ad889ee87cd7109ec5666a7  # v5.0.4
  with:
    path: ~/.cache/pip
    key: ${{ runner.os }}-pip-${{ hashFiles('**/requirements.txt') }}
```

**Savings:** ~1.5 min per job

#### 2. Pytest Cache

**Before:** Full test discovery every run

**After:** Cache test results

```yaml
- name: Cache pytest
  uses: actions/cache@668228422ae6a00e4ad889ee87cd7109ec5666a7  # v5.0.4
  with:
    path: src/.pytest_cache
    key: ${{ runner.os }}-pytest-${{ hashFiles('**/tests/**') }}
```

**Savings:** ~10-20 seconds

#### 3. Parallel Test Execution

**Before:** Tests run sequentially

**After:** Tests run in parallel

```bash
# Install pytest-xdist
pip install pytest-xdist

# Run tests in parallel
pytest tests/ -n auto  # Auto-detect CPU count
pytest tests/ -n 4     # Use 4 workers
```

**Savings:** 30-50% reduction in test time

#### 4. Skip Slow Tests

**Mark slow tests:**

```python
@pytest.mark.slow
def test_long_running_operation():
    # Takes 30+ seconds
    pass
```

**Skip in CI:**

```yaml
- name: Run Tests (skip slow)
  run: pytest tests/ -m "not slow"
```

**Savings:** Variable, depends on slow tests

#### 5. Optimize Matrix

**Before:** Test all versions

```yaml
matrix:
  python-version: ["3.11", "3.12", "3.13"]
```

**After:** Primary version + periodic full matrix

```yaml
matrix:
  python-version: ["3.13"]  # Fast feedback

# Full matrix on:
# - Pull requests to main
# - Nightly builds
# - Release tags
```

**Savings:** ~16 min (2 fewer versions)

### Recommended Optimizations

#### Phase 1: Quick wins

1. Add pip caching
2. Add pytest caching
3. Skip slow tests on non-main branches

**Expected improvement:** 15 min → 10 min

#### Phase 2: Medium effort

1. Use pytest-xdist for parallel tests
2. Optimize test fixtures
3. Conditional matrix (single version for PRs)

**Expected improvement:** 10 min → 7 min

#### Phase 3: Advanced

1. Split test suite into shards
2. Use self-hosted runners
3. Implement test impact analysis

**Expected improvement:** 7 min → 5 min

---

## Security Considerations

### Secrets Management

**Never commit:**

- API keys
- Passwords
- Private keys
- Tokens
- Certificates

**Always use GitHub Secrets:**

```yaml
- name: Use Secret
  env:
    TOKEN: ${{ secrets.API_TOKEN }}
  run: |
    # Secret available as $TOKEN
    # Never echo the value!
```

### Security Scanning

**Bandit security scanner:**

```yaml
- name: Security Scan
  run: bandit -r src/ -c pyproject.toml
```

**Common issues caught:**

- Hardcoded passwords
- SQL injection
- Use of `eval()`/`exec()`
- Insecure random

### Dependency Security

**Dependabot alerts:**

1. Enable Dependabot in repository settings
2. Review alerts weekly
3. Update vulnerable dependencies promptly

**Example:**

```yaml
# .github/dependabot.yml — github-actions excerpt
version: 2
updates:
  - package-ecosystem: "github-actions"
    directory: "/"
    schedule:
      interval: "weekly"
    groups:
      codeql-action:
        patterns:
          - "github/codeql-action*"
```

The `codeql-action` group updates `init` / `autobuild` / `analyze` in `codeql.yml` and `upload-sarif` in `ci.yml` together. Pip updates remain a separate `package-ecosystem: pip` entry.

### Code Scanning

**Live workflow:** `.github/workflows/codeql.yml` (SHA-pinned `github/codeql-action` v4, not a floating `@v2` tag).

1. Confirm `Analyze (python)` is green on the PR.
2. Open GitHub Security → Code scanning and clear **error** / **high-or-higher** alerts (ruleset `code_scanning` gate).
3. When Dependabot opens a `codeql-action` group PR, review **both** `codeql.yml` and `ci.yml` (Bandit `upload-sarif` shares the pin).

```yaml
# .github/workflows/codeql.yml — pins are SHAs; Dependabot updates the comment.
- name: Initialize CodeQL
  uses: github/codeql-action/init@SHA  # v4.x.y
  with:
    languages: ${{ matrix.language }}
    queries: +security-and-quality
```

### Claude Code assistant

`claude.yml` is an optional assistant, not a merge gate. The contract is [Claude Code workflow](CICD_REFERENCE.md#claude-code-workflow).

1. Mention `@claude` as its own word in a new issue comment, a pull-request review comment, a submitted review body, or the title or body of an issue you are opening. Case does not matter: the workflow `if` and the action both ignore it.
2. Do not expect a pull-request description, an issue edit, or an assignee change to call the model. Assigning an issue whose text already contains `@claude` starts the job, then the action skips (`assignee_trigger` is unset).
3. The actor must be a human with write access. Bot comments are not on `allowed_bots`, so a matching bot comment fails the step.
4. Confirm the repo has `ANTHROPIC_API_KEY` as a repository secret. Juniper repos are user-owned, so no organization secret can reach them. The step passes no other auth input.
5. A Dependabot pull request that only changes the `anthropics/claude-code-action` `uses:` line and its `# vX.Y.Z` comment is the expected shape. It is not in the `codeql-action` group. The SHA stays on the `uses:` line and the version in its `# vX.Y.Z` comment; do not copy either into these docs.

---

## Emergency Procedures

### Build System Down

**Symptoms:**

- All workflows failing
- GitHub Actions unavailable
- Runners not available

**Actions:**

1. Check [GitHub Status](https://www.githubstatus.com)
2. If outage, wait for resolution
3. Communicate to team
4. Delay merges until restored

**Workaround:**

```bash
# Run tests locally before merge
pytest tests/ --cov=. -v

# Get manual approval from maintainer
# Merge with --no-verify if urgent
```

### Critical Bug in Production

**Scenario:** Need to deploy fix immediately

**Procedure:**

```bash
# 1. Create hotfix branch
git checkout -b hotfix/critical-fix

# 2. Make minimal fix
vim src/broken_module.py

# 3. Test locally
pytest tests/ -v

# 4. Commit
git commit -am "hotfix: Fix critical bug"

# 5. Push
git push origin hotfix/critical-fix

# 6. Create PR
# Title: "[HOTFIX] Fix critical bug"

# 7. Request immediate review

# 8. If CI taking too long and fix is verified:
# - Get approval from 2+ maintainers
# - Merge despite CI running
# - Monitor CI completion
# - Revert if CI fails
```

### Coverage Threshold Blocking Valid Work

**Scenario:** Coverage drop due to external factors

**Temporary bypass:**

```yaml
# .github/workflows/ci.yml
- name: Check Coverage Threshold
  run: |
    # Temporarily disabled due to refactoring
    echo "Coverage check disabled - Issue #789"
  continue-on-error: true
```

**Process:**

1. Create issue documenting reason
2. Set deadline for re-enabling
3. Announce to team
4. Track progress on issue
5. Re-enable threshold
6. Close issue

### Flaky Test Epidemic

**Scenario:** Multiple tests failing intermittently

**Immediate action:**

```bash
# Disable flaky tests temporarily
# File: tests/unit/test_flaky.py

@pytest.mark.skip(reason="Flaky - Issue #456")
def test_problematic():
    pass
```

**Create issues:**

```markdown
# Issue: Fix flaky test_websocket_connection

## Symptoms
- Fails ~30% of time
- ConnectionRefusedError
- Only on CI, not local

## Investigation needed
- [ ] Check timing assumptions
- [ ] Review WebSocket lifecycle
- [ ] Add retries
- [ ] Improve test isolation

## Deadline
Fix by: 2025-11-12

### Track and fix systematically
```

- Unit-test matrix uses `--cov-fail-under=80` from workflow env and pytest command line.

## Troubleshooting by Failing Job

### `unit-tests` failing on one Python version only

- Reproduce with that interpreter locally.
- Confirm dependency compatibility with `conf/requirements_ci.txt`.
- Re-run marker-filtered command from this manual.

### `lockfile-check` fails with diff

- Recompile `requirements.lock` with `--extra juniper-data`, `--extra juniper-cascor`, `--extra observability`, and `--upgrade`.
- Freshness compares pin lines only. It uses `requirements.lock` as a `--constraint`. It fails when `pyproject.toml` has drifted past those pins.
- A floor bump that exists only in `conf/requirements_ci.txt` leaves this job green. The lock diff on that PR is the `--upgrade` regen described in [Dependabot lockfile automation](#runbook-dependabot-lockfile-automation).

### `docs` fails

- Run `scripts/check_doc_links.py` with workflow excludes and `--cross-repo skip`.
- Fix broken relative paths or heading anchors.

### `dependency-docs` fails

- Re-run `scripts/generate_dep_docs.sh` locally.
- Validate `conf/conda_environment_ci.yaml` parses and contains dependencies.

### `docker-build` fails

- Build local image from root `Dockerfile`.
- Start container and verify `/v1/health` response.
- Check image startup logs for import/config errors.

### `security` fails

- For Gitleaks: the step log names the rule, file, and line. Treat the finding as a secret until it is classified. A historical false positive is one commit-scoped line in `.gitleaksignore`. See [Gitleaks secrets scan](#runbook-gitleaks-secrets-scan).
- `test_gitleaks_config.py` fails in this job when the binary is missing (`GITLEAKS_PARITY_REQUIRED=1`) or when `.gitleaks.toml` no longer extends the default ruleset. `test_gitleaks_pr_scan.py`, which the same step runs, fails too when the binary is missing, and when a planted token is not found or a clean range is not passed. The unit lane skips the real-engine cases without a binary. This job must not.
- For Bandit: review `reports/security/bandit.txt` and prioritize medium/high findings. On a pull request a failed SARIF upload also fails this job. See [CodeQL analysis](#runbook-codeql-analysis).
- For pip-audit: update vulnerable dependencies and regenerate the lockfile.

### `Analyze (python)` fails (CodeQL)

- This check comes from `.github/workflows/codeql.yml`, not from the `ci.yml` `Security Scans` job.
- Open the workflow log for the `Perform CodeQL Analysis` step, then GitHub Security → Code scanning for alert details.
- Do not "fix" a red CodeQL pin bump by reverting only `codeql.yml` or only `ci.yml` — Dependabot groups every `github/codeql-action*` use onto one SHA.
- A green `Quality Gate` with a red `Analyze (python)` is **not** merge-safe.

### `Verify AGENTS.md Last Updated` fails

This check is `.github/workflows/agents-md-touch-up.yml`, and it runs only when the pull request touches `AGENTS.md`. Full contract: [AGENTS.md date check](#runbook-agentsmd-date-check).

- Read the `::error::` annotation. Write `**Last Updated**:` as the UTC date it prints, with the colon tight against the bold markers.
- A future date fails. A value that is not `YYYY-MM-DD` fails.
- A missing field warns and this job passes. `Documentation Links` then fails `juniper-lint-agents-md-header`.
- A `**Version**:` value that differs from `pyproject.toml` `[project].version` fails `juniper-lint-agents-md-version` in that same job, on every CI run.

## References

- [CI/CD Quick Start](CICD_QUICK_START.md)
- [CI/CD Environment Setup](CICD_ENVIRONMENT_SETUP.md)
- [CI/CD Reference](CICD_REFERENCE.md)
- [Testing Manual](../testing/TESTING_MANUAL.md)
