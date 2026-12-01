"""Shared admission and runtime selection for new Logos installations."""

from dataclasses import dataclass, replace
from functools import partial
from pathlib import Path

from . import constants, config_store, doctor, installer, maintenance, network, runtime_library
from .app import UserExitedFromAsk
from .config import Config, EphemeralConfiguration, PersistentConfiguration


@dataclass(frozen=True)
class InstallDraft:
    product: str
    destination: str
    runtime: str
    install_dependencies: bool
    release: str = ""
    generation: str = ""
    stack: str = ""


@dataclass(frozen=True)
class NewInstallation:
    profile: str
    path: str
    selected: bool = False
    installed: bool = False
    version: str = ""
    trial_status: str = ""


def terminal_install(app):
    conf = app.conf
    destination = doctor.stored(conf, "install_dir") or app.ask(
        "Where should Logos be installed?", [conf.install_dir_default, constants.PROMPT_OPTION_DIRECTORY])
    runtime = doctor.stored(conf, "wine_appimage_path") or doctor.stored(conf, "wine_binary")
    if not runtime:
        runtime = app.ask("Choose Recommended Wine or a specific Wine executable.",
                          [constants.WINE_RECOMMENDED_SIGIL, constants.PROMPT_OPTION_FILE])
    elif runtime not in (constants.WINE_RECOMMENDED_SIGIL, constants.WINE_BETA_SIGIL):
        runtime = str(config_store.absolute_path(runtime, base=destination))

    draft = InstallDraft("Logos", str(destination), runtime, not conf.skip_install_system_dependencies)
    if not SetupService().install_draft(app, app._closing, draft):
        raise UserExitedFromAsk


class SetupService:
    def _preflight(self, app, candidate):
        report = doctor.inspect(candidate)
        self.doctor_report = report["summary"]
        self._doctor_profile = candidate.config_file_path
        errors = [item["summary"] for item in report["checks"] if item["status"] == "error"]
        if errors:
            raise maintenance.MaintenanceError("Installation preflight failed:\n" + "\n".join(errors))
        if app.ask(self.doctor_report + "\n\nReview installation preflight", ["OK", "Cancel"]) != "OK":
            raise UserExitedFromAsk

    @staticmethod
    def _candidate(app, document, path):
        candidate = Config(EphemeralConfiguration.project(document, str(path), environment={}), app)
        raw = PersistentConfiguration.from_document(document, {})
        raw._file_path = str(path)
        raw._file_bytes = candidate._raw._file_bytes
        candidate.rebind(raw)
        return candidate

    @staticmethod
    def _validate_proposal(conf, draft, document):
        """Use the same pure projection as rebind before approving any writes."""
        old = conf._overrides
        projected = EphemeralConfiguration.project(
            document, conf.config_file_path, environment=old.environment,
            cli_overrides=old.cli_overrides, runtime_selection=old.runtime_selection,
        )
        overlays = config_store.apply_changes(old.environment, old.runtime_selection, conf.config_file_path)
        effective = PersistentConfiguration.from_document(document, overlays)
        SetupService._validate_product_source(projected)
        destination = Path(draft.destination).expanduser().resolve()
        install = projected.install_dir or effective.install_dir
        prefix = projected.wine_prefix or destination / "data/wine64_bottle"
        binaries = projected.installer_binary_dir or destination / constants.RELATIVE_BINARY_DIR
        if (Path(install).resolve() != destination
                or Path(prefix).resolve() != destination / "data/wine64_bottle"
                or Path(binaries).resolve() != destination / constants.RELATIVE_BINARY_DIR
                or effective.faithlife_product != draft.product
                or effective.faithlife_product_release_channel != "stable"
                or effective.app_release_channel != "stable"
                or (projected.faithlife_product_version or effective.faithlife_product_version) != "10"):
            raise maintenance.MaintenanceError("Saved or invocation overrides conflict with this installation draft")

        selected = projected.wine_appimage_path or effective.wine_binary
        if selected in (constants.WINE_RECOMMENDED_SIGIL, constants.WINE_BETA_SIGIL):
            matches = selected == draft.runtime
        else:
            selected = Path(selected).expanduser()
            if not selected.is_absolute():
                selected = destination / selected
            matches = selected.resolve() == Path(draft.runtime).expanduser().resolve()
        if not matches:
            raise maintenance.MaintenanceError("The proposed configuration selects another Wine runtime")
        if draft.release and effective.faithlife_product_release != draft.release:
            raise maintenance.MaintenanceError("The proposed configuration selects another product release")

    @staticmethod
    def _validate_product_source(projected):
        if projected.faithlife_installer_download_url or projected.faithlife_installer_name:
            raise maintenance.MaintenanceError(
                "Custom installer sources are not supported by stable Logos setup")

    @staticmethod
    def _latest_target(app):
        lookup = app.conf._network.product_release("Logos", "10", "stable")
        app.checkpoint()
        if lookup.status != "ok" or lookup.stale or not lookup.versions:
            raise maintenance.MaintenanceError("The latest stable Logos release is unavailable. Check and retry")
        state = network.product_update_state("0.0", lookup)
        if not state.actionable:
            raise maintenance.MaintenanceError("The stable Logos release target is invalid or unavailable")
        return state.target

    @staticmethod
    def _release_changes(conf, target):
        changes = dict(faithlife_product="Logos", faithlife_product_version="10",
                       faithlife_product_release=target, faithlife_product_release_channel="stable",
                       app_release_channel="stable")
        document = config_store.apply_changes(conf._raw._saved, changes, conf.config_file_path)
        SetupService._validate_release_document(conf, target, document)
        return changes

    @staticmethod
    def _validate_release_document(conf, target, document):
        old = conf._overrides
        projected = EphemeralConfiguration.project(
            document, conf.config_file_path, environment=old.environment,
            cli_overrides=old.cli_overrides, runtime_selection=old.runtime_selection,
        )
        overlays = config_store.apply_changes(old.environment, old.runtime_selection, conf.config_file_path)
        effective = PersistentConfiguration.from_document(document, overlays)
        SetupService._validate_product_source(projected)
        if (effective.faithlife_product != "Logos" or effective.faithlife_product_release != target
                or (projected.faithlife_product_version or effective.faithlife_product_version) != "10"
                or effective.faithlife_product_release_channel != "stable"
                or effective.app_release_channel != "stable"):
            raise maintenance.MaintenanceError("An override conflicts with the latest stable Logos release")

    def install_draft(self, app, cancel, draft):
        destination = Path(draft.destination).expanduser()
        if not draft.destination.strip() or not destination.is_absolute():
            raise ValueError("Choose an absolute installation location")
        if draft.product != "Logos":
            raise ValueError("This interface installs Logos")
        if not draft.runtime.strip():
            raise ValueError("Choose a Wine runtime")

        overrides = app.conf._overrides
        expected_prefix = destination / "data/wine64_bottle"
        expected_bin = destination / constants.RELATIVE_BINARY_DIR
        for actual, expected in ((overrides.install_dir, destination), (overrides.wine_prefix, expected_prefix),
                                 (overrides.installer_binary_dir, expected_bin)):
            if actual and Path(actual).resolve() != expected.resolve():
                raise maintenance.MaintenanceError(
                    "The selected profile or invocation overrides target another installation. "
                    "Start with a separate empty configuration file for a new installation")

        changes = dict(
            faithlife_product=draft.product, faithlife_product_version="10",
            install_dir=str(destination), faithlife_product_release=draft.release or None,
            wine_binary=draft.runtime, wine_binary_code=None,
            faithlife_product_release_channel="stable", app_release_channel="stable",
        )
        document = config_store.apply_changes(app.conf._raw._saved, changes, app.conf.config_file_path)
        self._validate_proposal(app.conf, draft, document)

        if app.is_installed():
            raise maintenance.MaintenanceError("An installation is already selected. Use Updates or Repair")
        installer.require_new_prefix(expected_prefix)

        if not app.approve("Install this product?", f"{draft.product}\nConfiguration: {app.conf.config_file_path}\n"
                           f"Installation: {destination}\nPrefix: {expected_prefix}\nWine: {draft.runtime}\n"
                           f"Wineserver override: {overrides.wineserver_binary or 'Selected Wine companion'}"):
            return False
        app.checkpoint()

        target_draft = replace(draft, release=self._latest_target(app))
        snapshot = NewInstallation(app.conf.config_file_path, str(destination))
        target_draft, setup = runtime_library.setup_runtime(app, cancel, target_draft, snapshot)
        changes["wine_binary"] = target_draft.runtime
        changes["faithlife_product_release"] = target_draft.release
        document = config_store.apply_changes(app.conf._raw._saved, changes, app.conf.config_file_path)
        self._validate_proposal(app.conf, target_draft, document)

        self._preflight(app, self._candidate(app, document, app.conf.config_file_path))
        app.checkpoint()

        validate_release = partial(self._validate_release_document, app.conf, target_draft.release)
        validate_install = partial(self._validate_proposal, app.conf, target_draft)
        with app.conf.validated_writes(validate_install):
            with maintenance.change_selection(app.conf, str(destination), document=document):
                installer.require_new_prefix(expected_prefix)
                app.conf._change(**changes)
        with app.conf.validated_writes(validate_release):
            app.conf.skip_install_system_dependencies = not draft.install_dependencies
            admitted = maintenance.Context.from_app(app, prompt=False)
            if (admitted.install != destination.resolve() or admitted.prefix != expected_prefix.resolve()
                    or admitted.product != draft.product):
                raise maintenance.MaintenanceError("Installation context changed after confirmation")
            self._validate_proposal(app.conf, target_draft, app.conf._raw._saved)

            # A new installation must never reconcile an existing prefix as a side effect.
            with maintenance.installing(app, reconcile_pending=False) as context:
                if context != admitted:
                    raise maintenance.MaintenanceError("Installation context changed before setup")
                installer.require_new_prefix(expected_prefix)
                if setup:
                    installer.install(app, setup=setup)
                else:
                    installer.install(app)
        return True
