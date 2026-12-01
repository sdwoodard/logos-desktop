# Architecture

## Frontends and dispatch

`main.py` selects the graphical control panel on Wayland or X11 and the Textual
panel in a headless terminal. `commands.py` handles doctor, update status,
snapshot listing/selection and support preview/export before
normal configuration startup, logging and recovery. Other explicit actions use
`cli.py`, with graphical install and repair routed through Qt when selected.
`--dialog qt` and `--dialog tui` select an interface. The retained
`tk` spelling is an alias for Qt and does not load a Tk implementation.

Install the `gui` extra for graphical use. PySide6 Essentials supplies the Qt
Widgets, GUI, Core and D-Bus components. A missing optional GUI dependency produces
an actionable message. CLI help, status and recovery remain usable without it.

## Qt boundary

`qt/startup.py` owns the application, theme and window lifetime. `qt/app.py`
adapts the shared `App` interactions to owned workers. `qt/bridge.py` delivers
queued results, bounded progress and independent process observations.
`qt/dialogs.py` resolves each prompt once on confirmation, rejection or close.

Pages render immutable installation snapshots. `qt/services.py` performs runtime discovery,
inspection and operations away from the GUI thread. Installation controls remain
draft values until confirmed. Qt exposes Logos and latest stable releases, with
explicit refusal of conflicting invocation and custom-installer overrides.
Maintenance and settings use the same backend services as the terminal frontends.

`qt/theme.py` persists System, Light or Dark independently of installation profiles.
System follows Qt palette/scheme events and the asynchronous desktop appearance
portal. Semantic colors update without polling desktop configuration. Most controls
retain native styling. The primary action uses a palette-derived fill and text
contrast, with explicit disabled and focus states.

## Domain services

| Module | Responsibility |
| --- | --- |
| `app.py` | Interaction contract, owned workers, subscriptions and shutdown |
| `config.py`, `config_store.py` | Precedence, profile projection, migration and atomic merged saves |
| `file_transactions.py` | Bounded owned-file reads and journaled desktop publication with conflict-preserving rollback |
| `instance.py` | Canonical-prefix controller ownership, profile transfer and bounded local activation |
| `desktop.py` | Profile-bound desktop entries, serialized MIME integration and separate rollback |
| `doctor.py`, `support.py` | Read-only structured diagnostics, immutable sanitized snapshots and explicit archive publication |
| `maintenance.py` | Prefix admission, role leases, quiescence and recovery exclusions |
| `logos.py`, `processes.py` | Selected process identity, observations and bounded helper execution |
| `installer.py`, `wine.py`, `runtime.py` | Checked installation, Wine commands and recoverable runtime selection |
| `setup_service.py`, `runtime_library.py` | Shared setup draft validation, catalog choices, inventory and copy eligibility |
| `runtime_commands.py`, `runtime_recovery.py` | Selected-profile operations, complete prefix recovery and online-resume admission |
| `artifacts.py`, `network.py`, `metadata.py`, `releases.py`, `updates.py` | Accepted artifacts, bounded metadata and controller updates |
| `runtime_stacks.py`, `runtime_recipes.py` | Bundled exact stack facts, evidence policy and pinned preparation |
| `runtime_runners.py`, `runtime_filesystem.py` | Managed runner bytes, durable reservations and supported storage identities |
| `backup.py`, `backup_store.py` | Verified snapshots and recoverable user-data replacement |
| `control.py`, `repair.py`, `database.py` | Maintenance, explicit recovery and owned database policies |

Configuration writes reload and patch the selected file. Operation-scoped validators
inspect the merged document before publication. Runtime activation adopts the exact
document it validated and published rather than rereading a mutable file. Recovery
preserves unexpected changes instead of guessing which data may be overwritten.

### Runtime selection, trials and return

The bundled `logos_desktop/assets/runtime-stacks.json` identifies runners, recipes and product builds.
Evidence, version eligibility, availability and current selection are separate
facts. Known-affected content digests veto new ordinary setup, including imported
copies. Missing facts cannot erase a potentially applicable failure. Positive
evidence requires exact product, recipe, dependency and host observations. Local
trials never change bundled evidence. Catalog updates use controller distribution.

Runner downloads prepare verified bytes without executing Wine, touching a prefix
or changing a profile. Accepted runner copies live below XDG data in
`logos-desktop/runners`. Stable account coordination binds every known store,
inventory, owner preimage and pin through a journaled checkpoint. Uncertain records
block writers. Reconciliation uses preimage hashes and intended documents for
forward replay, with the previous registry retained to validate owner transitions.
It preserves conflicting later bytes.

Reservation owners declare exact generations and keep pins through interrupted
work. Explicit terminal settlement can reconcile several owners while preserving
uncertain owners' pins. Managed removal checks profile, trial and recovery
references before deleting an unused download. The low-level removal path
validates bytes and filesystem/subvolume identity through owned tombstones and
no-follow directory descriptors. It never selects a fallback or deletes external
runtimes, prefixes or shared dependencies.

Prepared recipe consumers use exact accepted Wine, ICU and standalone winetricks
inputs. New setup and existing-prefix apply use separate admission checks.
New setup verifies required Arial bytes and registration in the initialized
prefix before applying a recipe that requires Arial. Existing-prefix apply
uses a complete recovery point. Both paths check settings and companion
identity before changing the installation.

`runtime_trials.py` and `runtime_trial_worker.py` separate controller lifetime
from the reserved offline trial. `runtime_boundary.py` isolates its desktop
and network access. `runtime_recovery.py` manages the complete prefix point,
same-path return and retained newer generation. CLI and Qt expose status
while ordinary launch is blocked. See the [qualification procedure](RUNTIME-QUALIFICATION.md)
for the evidence needed to change a catalog recommendation.

To exercise actual transfers and unused-fixture deletion on disposable supported
storage, run `scripts/check-runtime-store.py --parent /absolute/test/parent` with
the candidate package installed. This downloads the catalog inputs, checks offline
reuse and removes only its own temporary runner store.

## Configuration and admission

New config, state, data and cache children use `logos-desktop` under absolute XDG
bases or standard home fallbacks. The Python namespace is `logos_desktop` and
the controller command is `logos-desktop`. Explicitly selected legacy files remain
readable inputs. Existing prefixes are not relocated. See
[configuration](CONFIGURATION.md) for paths and CLI examples. Legacy installation
discovery, profile import and reconstruction are retired. Ordinary profile selection
does not copy configuration or library data. Profile/portable saves and desktop/MIME
integration retain separate publication boundaries and conflict-preserving recovery.

Controller coordination is anchored to the actual account home at
`.local/state/logos-desktop/coordination`, independent of invocation HOME and XDG
overrides. Config aliases resolving to one canonical prefix share ownership.
Unconfigured controllers use a config identity. Profile transfer reserves the
destination before releasing the source. Controller ownership precedes prefix
admission, artifact/runtime admission and configuration writer locks. Shared desktop
integration uses a user-wide lock and must not acquire prefix ownership while
holding it. Existing recovery roots remain readable. Unknown historical XDG roots
are not found through a filesystem-wide scan.

A plain graphical duplicate can request focus over a private bounded local socket.
Explicit commands refuse conflicting ownership rather than becoming focus requests.
Read-only diagnostics bypass controller ownership. Scoped URL callbacks use
operation admission without creating a second controller or logging the URL.
Unmodified legacy binaries do not participate in these locks. Known active or
relevant unscopable legacy controllers require manual closure. Direct concurrent
legacy-binary use of the same prefix is unsupported.

## Diagnostics and operation outcomes

Doctor inspects stored paths, architecture, runtime headers, a vetted system Wine
command preview, free space, backup-folder availability, process and recovery state.
It does not repair or execute configured runtimes. A valid ELF header does not prove
Wine version compatibility. Unavailable facts remain unknown.

Support freezes allowlisted structured diagnostics. Preview renders every archive
member's exact text. Export validates the closed ZIP against that same snapshot
before private atomic publication. Raw config, logs, environment, cache and library
content are omitted. See [support](SUPPORT.md) for output-path and consent rules.

Snapshot listing reads metadata rather than hashing every payload. Restore verifies
the selected snapshot fully before exact source/target confirmation and recoverable
replacement. Missing historical source metadata remains unknown. See
[backups and restores](BACKUPS.md).

Stable product update state keeps stale, unchecked, failed, empty and unknown
installed-version results distinct from current or available. Update admission
refreshes installed metadata and validates effective configuration against the
checked newer stable target. Standalone replacement remains disabled. Explicitly
configured providers use the wheel-environment transaction for launch. System-package
ownership is detected and refused rather than overwritten by the wheel installer.
Provider setup creates scoped endpoint configuration without overwriting an
existing provider or fetching a release. Cancellation propagates through long reads, hashes and scans, while
safe commit boundaries preserve completed outcomes and pending recovery work.

User integration creates the stable command, generic menu entry and marked shell
PATH block. It validates existing content and permissions before journaled publication.
Interrupted setup retains recoverable intent and preserves conflicting later edits.

Normal controller close cancels prompts and observations, waits for owned mutations
to settle and detaches Logos. Explicit Stop validates selected process identities.
An indexer launch is distinct from its observed completion. Unknown worker exit
status is retained rather than inferred from a successful launcher exit.
