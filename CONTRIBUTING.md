# Contributing to LogosDesktop

Develop in a disposable account or container with its own configuration,
cache and Wine prefix. Use demonstration data for install, repair and restore.

## Source setup

The repository maintains two branches:

- `main` contains integrated release history.
- `staging` contains ongoing development and reviewed changes awaiting integration.

Use `staging` for development and target it when proposing changes. Releases are
identified by version tags. Integration into `main` follows maintainer acceptance.

Use an installed Python 3.12 or newer and a virtual environment. Install the `gui`
extra for the default Qt frontend. Do not replace the system Python to follow
these instructions.

```bash
git clone https://github.com/sdwoodard/logos-desktop.git
cd logos-desktop
git switch staging
python3 -m venv .venv
.venv/bin/python -m pip install '.[dev,gui]'
```

Alternatively, run `scripts/ensure-venv.sh` from any working directory. It creates
`.venv` beside the source using installed Python 3.12 or newer. Set `PYTHON` to an
interpreter path if needed. It preserves existing environments. Install
`'.[dev,gui]'` afterward for Qt development. See [installation](docs/INSTALL.md) for
the user-owned environment and launcher setup.

Run `.venv/bin/logos-desktop` to start the controller built from this checkout.
The Python namespace is `logos_desktop`. To open a saved profile, pass its path
with `-c`. To pick up later source changes after a regular `pip install`,
install the checkout again into the same virtual environment.
For a fresh setup in a disposable account, copy `scripts/sample-config.json`
from the checkout to a new profile path. Pass that path with `-c` and choose
the installation directory and runner during setup.

## Focused checks

The Pages installation guide is rendered from `docs/INSTALL.md`. After editing
that file or `scripts/install-guide-template.html`, install `Markdown==3.8.2`
in your development environment, run `python scripts/render-install-guide.py`
and include the updated `docs/install/index.html`. Use `--check` to verify it.

The product uses stdlib unittest. The manual workflow runs full inexpensive
discovery, including the retained utility tests. Use a disposable account/container
for the full suite. HOME/XDG overrides alone do not isolate the account-home
coordination namespace. For a focused offline test that uses its own fixtures:

```bash
.venv/bin/python -B -m unittest tests.test_artifacts -v
.venv/bin/ruff check
```

Qt uses the official PySide6 Essentials package. CLI and TUI use does not require
Qt. The legacy `--dialog tk` option is a compatibility alias for Qt.
Run Qt adapter checks with `QT_QPA_PLATFORM=offscreen` when no display is available.
Use a native desktop for compositor, keyboard, Wine and taskbar checks.

Tests use local response and filesystem fixtures. They should run without public
network access or a particular checkout name, home setup or directory block size.
In a disposable account, the full command is
`.venv/bin/python -B -m unittest discover -s tests -t . -p 'test*.py' -v`.
Build with `.venv/bin/python -m build` after installing `build` in that
environment. Install the wheel in a fresh environment outside the checkout
and verify its entry points, resources and documentation links.

## Live installer compatibility

Run `python -m scripts.check_logos_installer` from the checkout with the
development environment active. This downloads the latest stable Logos MSI
into temporary storage, checks its identity and format, and removes it without
running Wine. Use `--resolve` to check just the feed or `--release 56.0.0.0242`
to reproduce a particular build.

The **Stable Logos installer compatibility** workflow checks the feed daily on
the default branch. It downloads a new release on detection and repeats the
check when the commit or UTC week changes. Only the successful result is
cached. A manual run always downloads the installer. Enable GitHub Actions
failure notifications to receive alerts. Check the failed step for feed or
transport errors before investigating parser compatibility. A passing check
covers download and validation. Test installation and launch separately in a
disposable prefix.

## Changes and review

Keep useful regression tests around data safety, downloads, updates, configuration
and process ownership. Prefer deterministic offline fixtures. Add tests for
important behavior rather than every touched line or UI label.

Use clear names, logical whitespace and direct control flow. Explain consequential
constraints in comments. New abstractions need a concrete clarity, reuse or lifetime
benefit. Authored comments, docstrings and human-facing Markdown must not contain
em dashes, semicolons or canned phrasing. Preserve required license text and
literal source evidence.

Use repository issues and pull requests for feedback and changes. Include the triggering
condition and validation limits. Keep credentials and support archives out of
commits. Retain [LICENSE](LICENSE) and the [required asset notices](docs/NOTICES.md).

The [architecture map](docs/ARCHITECTURE.md) describes the backend boundaries.
Domain operations use the shared App interface rather than hard-coding a frontend.

## Catalog contributions

For changes to Wine recommendations, follow the [qualification procedure](docs/RUNTIME-QUALIFICATION.md).
Record the exact runner, recipe, product and host for each result. A passing
local trial is useful feedback for that installation. A catalog promotion
requires reproducible evidence on both reference desktops.

## Find a first task

These are suggested bounded contributions, not assigned or preapproved issues:

- Reproduce one documentation command in a disposable environment. Likely files:
  `docs/INSTALL.md` and `docs/SUPPORT.md`. Report exact versions and the failing step, then
  propose a corrected command without broadening support claims.
- Add one regression for a demonstrated profile-selection failure. Start at
  `tests/test_config.py` or `tests/test_instance.py`. Show the failing behavior
  before the fix and verify that another profile stays unchanged.
- Improve one keyboard-access problem in a dialog. Start at
  `logos_desktop/qt/dialogs.py` and `tests/test_qt_frontend.py`. Describe the native
  reproduction and verify focus, Escape/cancel and the affected workflow.

Open a focused issue before a large feature or package-channel change. For a pull
request, describe the problem, relevant files, result and checks actually run.
Keep unrelated formatting out of the diff. The maintainer reviews data ownership,
failure handling, readability and user-facing claims before merging.
