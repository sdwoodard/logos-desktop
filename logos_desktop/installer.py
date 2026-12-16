import logging
import os
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from contextvars import ContextVar
from pathlib import Path
from typing import Optional

from logos_desktop.app import App

from . import constants
from . import artifacts
from . import maintenance
from . import network
from . import runtime
from . import system
from . import utils
from . import wine

from logos_desktop.system import OpenGLIncompatible


@dataclass(frozen=True)
class ProductInstaller:
    """Keep the target release attached to the exact accepted MSI generation."""
    release: str
    artifact: artifacts.AcceptedArtifact


@dataclass(frozen=True)
class ManagedSetup:
    generation: str
    artifact: artifacts.AcceptedArtifact
    release: str
    prepared: object | None
    host: tuple


def require_new_prefix(prefix):
    if (prefix.parent.is_symlink() or prefix.is_symlink()
            or (prefix.exists() and (not prefix.is_dir() or any(prefix.iterdir())))):
        raise maintenance.RecoveryRequired("Use an empty installation for new setup. Existing data needs recovery.")


_new_setup = ContextVar("managed_new_setup", default=None)


# This step doesn't do anything per-say, but "collects" all the choices in one step
# The app would continue to work without this function
def ensure_choices(app: App):
    app.installer_step_count += 1

    app.status("Asking questions if needed…")

    # Prompts (by nature of access and debug prints a number of choices the user has
    logging.debug(f"> {app.conf.faithlife_product=}")
    logging.debug(f"> {app.conf.faithlife_product_version=}")
    logging.debug(f"> {app.conf.faithlife_product_release=}")
    logging.debug(f"> {app.conf.install_dir=}")
    logging.debug(f"> {app.conf.installer_binary_dir=}")
    # Runtime resolution waits until the dependency phase has completed.
    logging.debug(f"> {app.conf.faithlife_product_icon_path}")
    logging.debug(f"> {app.conf.faithlife_installer_download_url}")
    app.status("Install is running…")

def ensure_install_dirs(app: App):
    app.installer_step_count += 1
    ensure_choices(app=app)
    app.installer_step += 1
    app.status("Ensuring installation directories…")
    bin_dir = Path(app.conf.installer_binary_dir)
    bin_dir.mkdir(parents=True, exist_ok=True)
    logging.debug(f"> {bin_dir} exists?: {bin_dir.is_dir()}")

    logging.debug(f"> {app.conf.install_dir=}")
    logging.debug(f"> {app.conf.installer_binary_dir=}")

    logging.debug(f"> {app.conf.wine_prefix=}")


def ensure_sys_deps(app: App):
    app.installer_step_count += 1
    ensure_install_dirs(app=app)
    app.checkpoint()
    app.installer_step += 1
    app.status("Ensuring system dependencies are met…")

    if not app.conf.skip_install_system_dependencies:
        system.check_incompatibilities(app)
        utils.install_dependencies(app)
        logging.debug("> Done.")
    else:
        logging.debug("> Skipped.")


def check_for_known_bugs(app: App):
    """Checks for any known bug conditions and recommends user action.
    This is a best-effort check
    """
    # Begin workaround #435
    # FIXME: #435 Remove this check when the issue is fixed upstream in wine    
    # Check to see if our default browser is chromium, google-chrome, brave, or vivaldi 
    # in that case prompt the user to switch to the wine beta channel
    #
    # This check is best-effort and may fail if the .desktop entry for chromium uses a naming convention
    # other than the one used on the debian package.

    chromium_detected: bool = False
    snap_or_flatpak_detected: bool = False

    try:
        result = system.run_command(
            "xdg-mime query default x-scheme-handler/https"
        )
        if result:
            command_output: str = result.stdout
            desktop_file_name = command_output.strip()
            command_output = desktop_file_name.lower()

            # Abbr. list from https://en.wikipedia.org/wiki/Chromium_(web_browser)#Browsers_based_on_Chromium
            # Known chromium based .desktops:
            # chromium_chromium.desktop - Debian Chromium (.deb and snap)
            # google-chrome and com.google.Chrome.desktop - Debian Google Chrome
            # brave-browser.desktop and com.brave.Browser.desktop - Debian Brave
            # vivaldi-stable.desktop - Debian Vivaldi
            # dooble.desktop - Debian Dooble
            # opera.desktop - Debian Opera
            # org.qutebrowser.qutebrowser.desktop - Debian Qutebrowser
            # org.kde.falkon.desktop - Debian Falkon
            if (
               "chromium" in command_output
               or "chrome" in command_output
               or "brave" in command_output
               or "vivaldi" in command_output
               or "dooble" in command_output
               or "falkon" in command_output
               or "qutebrowser" in command_output
               or "opera" in command_output
            ):
               chromium_detected = True
            
            # Now check the .desktop's Exec line for either "flatpak" or "/snap/bin" if either are found, fail as well.
            xdg_data_dirs = os.getenv("XDG_DATA_DIRS", "/usr/local/share:/usr/share")
           
            found: bool = False

            for xdg_data_dir in xdg_data_dirs.split(":"):
                desktop_file_path = (Path(xdg_data_dir) / "applications" / desktop_file_name)
                if desktop_file_path.exists():
                    found = True
                    lines = desktop_file_path.read_text().splitlines()
                    lines = list(filter(lambda line: line.lower().startswith("exec="), lines))
                    if any("/snap/bin" in line or "flatpak" in line for line in lines):
                        snap_or_flatpak_detected = True
            
            if not found:
                logging.warning("Cannot find the desktop file in question")
    except subprocess.CalledProcessError as e:
        logging.warning(
            "Failed to check if chromium will be used - "
            "sign in button MAY NOT function if chromium is the default browser. "
            f"Error was as follows: {e}"
        )

    if chromium_detected or snap_or_flatpak_detected:
        if chromium_detected:
            logging.warning("Detected chromium based browser")
        elif snap_or_flatpak_detected:
            logging.warning("Detected snap or flatpak browser")
        if app.conf.wine_binary == constants.WINE_RECOMMENDED_SIGIL:
            logging.info("Switching user to the beta wine branch due to issue #435")
            app.conf.wine_binary = constants.WINE_BETA_SIGIL
        elif app.conf.wine_binary == constants.WINE_BETA_SIGIL:
            # No need to do anything
            pass
        else:
            logging.warning("Sign In button may not launch the browser due to issue #435")

    # End workaround #435

def check_opengl(app: App):
    app.status("Checking available OpenGL version…")
    try:
        opengl_version, reason = system.check_opengl_version(app)
        app.status(reason)
    except OpenGLIncompatible:
        app.status("Incompatible OpenGL version.")
        question = "Incompatible OpenGL version. Logos will be unable to launch. Should the install continue anyways?"
        if app.approve(question):
            logging.debug("> User continuing with incompatible OpenGL.")
        else:
            from .app import UserExitedFromAsk

            raise UserExitedFromAsk

    logging.debug("> Done.")


def check_system_compatibility(app: App):
    try:
        check_for_known_bugs(app=app)
    except Exception:
        logging.exception("Failed to check for known bugs - assuming everything is fine and continuing install.")
    if (
        app.conf.faithlife_product_version != '9'
        and not str(app.conf.wine_binary).lower().endswith('appimage')
        and app.conf.wine_binary not in [constants.WINE_BETA_SIGIL, constants.WINE_RECOMMENDED_SIGIL]
    ):
        return

    check_opengl(app=app)


@maintenance.changes_installation
def select_recommended_wine(app: App):
    """Prepare an available stable runtime before publishing the user's new selection."""
    lookup = app.conf._network.wine_appimage_release()
    if lookup.status != "ok" or lookup.stale or lookup.release is None or lookup.release.error:
        raise maintenance.MaintenanceError(lookup.message or "Recommended Wine download is unavailable")
    native = utils.current_native_wine(app, lookup.release)
    app.checkpoint()
    if native is not None:
        app.conf.wine_binary = native
        return

    accepted = network.download_recommended_appimage(app, lookup.release)
    app.checkpoint()
    runtime.activate(app, accepted)


def ensure_appimage_download(app: App):
    app.installer_step_count += 1
    ensure_sys_deps(app=app)
    app.checkpoint()
    check_system_compatibility(app=app)
    app.installer_step += 1

    if (
        app.conf.faithlife_product_version != '9'
        and not str(app.conf.wine_binary).lower().endswith('appimage')
        and app.conf.wine_binary not in [constants.WINE_RECOMMENDED_SIGIL, constants.WINE_BETA_SIGIL]
    ):
        return
    app.status("Ensuring wine AppImage is downloaded…")

    filename = Path(app.conf.wine_binary).name
    if Path(app.conf.wine_binary) != Path(app.conf.installer_binary_dir) / filename:
        logging.debug("Preserving the explicitly selected external AppImage")
        return
    versions = app.conf._network.wine_appimage_versions()
    release = next((release for release in (versions.latest, versions.pre_release)
                    if release is not None and release.name == filename), None)
    if release is None:
        logging.debug("The selected custom AppImage has no managed release URL")
        return
    if release.error:
        raise artifacts.ArtifactError(release.error)
    accepted = network.logos_reuse_download(
        release.download_url,
        release.name,
        app.conf.installer_binary_dir,
        app=app,
        kind="appimage",
        digest=release.digest,
        size=release.size,
    )
    runtime.activate(app, accepted)


def ensure_wine_executables(app: App):
    app.installer_step_count += 1
    setup = _new_setup.get()
    if setup:
        ensure_sys_deps(app)
        app.checkpoint()
        check_opengl(app)
        runtime.activate(app, setup.artifact, setup_generation=setup.generation)
        return
    ensure_appimage_download(app=app)
    app.checkpoint()
    app.installer_step += 1
    app.status("Ensuring wine executables are available…")

    create_wine_appimage_symlinks(app=app)
    wine.require_compatible(app, app.conf.wine64_binary)

    # PATH is modified if wine appimage isn't found, but it's not modified
    # during a restarted installation, so shutil.which doesn't find the
    # executables in that case.
    logging.debug(f"> {app.conf.wine_binary=}")
    logging.debug(f"> {app.conf.wine64_binary=}")
    logging.debug(f"> {app.conf.wineserver_binary=}")


def ensure_winetricks_executable(app: App):
    app.installer_step_count += 1
    ensure_wine_executables(app=app)
    app.checkpoint()
    app.installer_step += 1
    app.status("Ensuring winetricks executable is available…")

    setup = _new_setup.get()
    if setup and setup.prepared:
        asset = next(d for d in setup.prepared.dependencies if d.dependency.role == "winetricks")
        system.ensure_winetricks(app, prepared=asset)
    else:
        system.ensure_winetricks(app=app)

    logging.debug(f"> {app.conf.winetricks_binary} is executable?: {os.access(app.conf.winetricks_binary, os.X_OK)}")


def product_installer_url(product, major, release):
    return f"https://downloads.logoscdn.com/LBS{major}/Installer/{release}/{product}-x64.msi"


def ensure_product_installer_download(app: App):
    app.installer_step_count += 1
    ensure_winetricks_executable(app=app)
    app.checkpoint()
    app.installer_step += 1
    app.status(f"Ensuring {app.conf.faithlife_product} installer is downloaded…")

    release = app.conf.faithlife_product_release
    wine.product_release(release)
    product = app.conf.faithlife_product
    major = app.conf.faithlife_product_version
    overrides = app.conf._overrides
    name = getattr(overrides, "faithlife_installer_name", None) or f"{product}_v{release}-x64.msi"
    url = getattr(overrides, "faithlife_installer_download_url", None) or product_installer_url(product, major, release)
    accepted = network.logos_reuse_download(
        url,
        name,
        str(Path(app.conf.install_dir) / "data"),
        app=app,
        kind="msi",
        msi_expectation=artifacts.MsiExpectation(product, release),
    )
    return ProductInstaller(release, accepted)


def configure_prepared_stack(app: App, prepared, *, observed_settings, host_facts, advanced=False,
                             require_tested=False):
    """Configure a new empty prefix from accepted inputs under caller-owned admission.

    M4 owns existing-prefix apply and recovery. Setup integration consumes this seam
    after its product target and explicit runtime choice have been resolved.
    """
    from . import compatibility, runtime_recipes, runtime_stacks

    if not maintenance.installation_owned():
        raise maintenance.MaintenanceError("Prepared setup needs owned installation admission")
    context = maintenance.Context.from_app(app, prompt=False)
    if context.prefix.exists() and any(context.prefix.iterdir()):
        raise maintenance.MaintenanceError("Existing prefixes require complete recovery before recipe application")
    raw = app.conf._raw
    if raw.faithlife_product != "Logos" or not runtime_stacks.same_product_build(
            raw.faithlife_product_release, prepared.stack.product_build):
        raise maintenance.MaintenanceError("Prepared product does not match")
    if any(key not in prepared.recipe.settings or prepared.recipe.settings[key] != value
           for key, value in observed_settings.items()):
        raise maintenance.MaintenanceError("Custom settings need a separately authorized recipe change")
    inputs = {item.dependency.role: item for item in prepared.dependencies}
    if set(inputs) != {"icu", "winetricks"}:
        raise maintenance.MaintenanceError("This prepared setup handler requires ICU and winetricks inputs")
    prepared.check()
    inputs_for_assessment = dict(
        product=raw.faithlife_product, product_build=raw.faithlife_product_release,
        settings=dict(prepared.recipe.settings),
        dependencies={item.dependency.role: item.artifact.sha256 for item in prepared.dependencies},
        availability="cached", runner_sha256=prepared.runner.sha256,
    )
    assessment = runtime_stacks.assess_new_setup(prepared.catalog, prepared.stack, host=host_facts,
                                                  **inputs_for_assessment)
    if (require_tested and assessment.evidence not in ("tested", "tested-if-arial-verified")) or not (
        assessment.selectable or advanced and assessment.evidence == "experimental"
    ):
        raise maintenance.MaintenanceError("Prepared setup refused: " + assessment.reason)
    runner = prepared.catalog.runners[prepared.stack.runner_id]
    version = compatibility.parse_wine_version(dict(runner.companions)["wine"])
    eligible, reason = wine.check_wine_rules(version, raw.faithlife_product_release, "10")
    if not eligible or version.channel.value != "stable" and not advanced:
        raise maintenance.MaintenanceError("Prepared setup needs an eligible explicit runtime choice: " + reason)
    with runtime.prepared_inputs(app, prepared):
        helper = system.ensure_winetricks(app, prepared=inputs["winetricks"])
        wine.initializeWineBottle(str(prepared.runner.path), app)
        if prepared.recipe.host.get("font-arial") == "present":
            wine.install_fonts(app)
            host_facts = {**host_facts, "font-arial": "present"}
        verified = runtime_stacks.assess(prepared.catalog, prepared.stack, host=host_facts, **inputs_for_assessment)
        if (require_tested and verified.evidence != "tested") or not (
                verified.selectable or advanced and verified.evidence == "experimental"):
            raise maintenance.MaintenanceError("Initialized installation does not match: " + verified.reason)
        runtime_recipes.apply_settings(app, prepared, observed_settings)
        wine.enforce_icu_data_files(app, prepared=inputs["icu"])
    return helper


def ensure_wineprefix_init(app: App):
    app.installer_step_count += 1
    accepted = ensure_product_installer_download(app=app)
    app.checkpoint()
    app.installer_step += 1
    app.status("Ensuring wineprefix is initialized…")
    setup = _new_setup.get()
    if setup and setup.prepared:
        configure_prepared_stack(app, setup.prepared, observed_settings={}, host_facts=dict(setup.host),
                                 require_tested=True)
        wine.wineserver_wait(app)
        return accepted

    init_file = Path(f"{app.conf.wine_prefix}/system.reg")
    logging.debug(f"{init_file=}")
    if not init_file.is_file():
        init_file.parent.mkdir(parents=True, exist_ok=True)
        logging.debug(f"{init_file} does not exist")
        logging.debug("Initializing wineprefix.")
        wine.initializeWineBottle(app.conf.wine64_binary, app)
        # wine.light_wineserver_wait()
        wine.wineserver_wait(app)
        logging.debug("Wine init complete.")
    logging.debug(f"> {init_file} exists?: {init_file.is_file()}")
    return accepted


def ensure_wineprefix_config(app: App):
    app.installer_step_count += 1
    accepted = ensure_wineprefix_init(app=app)
    app.checkpoint()
    app.installer_step += 1
    app.status("Ensuring wineprefix configuration…")
    setup = _new_setup.get()
    if setup and setup.prepared:
        wine.sync_desktop_theme(app)
        return accepted

    # Force winemenubuilder.exe='' in registry.
    logging.debug("Setting wineprefix registry to ignore winemenubuilder.exe.")
    wine.disable_winemenubuilder(app=app, wine64_binary=app.conf.wine64_binary)

    # Force fontsmooth=rgb in registry.
    logging.debug("Setting fontsmoothing=rgb in wineprefix registry.")
    wine.set_fontsmoothing_to_rgb(app=app, wine64_binary=app.conf.wine64_binary)
    wine.configure_wpf_rendering(app)
    wine.sync_desktop_theme(app)
    return accepted


def ensure_fonts(app: App):
    """Ensure the arial font is installed"""
    app.installer_step_count += 1
    accepted = ensure_wineprefix_config(app=app)
    app.checkpoint()
    app.installer_step += 1

    wine.install_fonts(app)
    return accepted


def ensure_icu_data_files(app: App):
    app.installer_step_count += 1
    accepted = ensure_fonts(app=app)
    app.checkpoint()
    app.installer_step += 1
    app.status("Ensuring ICU data files are installed…")
    logging.debug('- ICU data files')

    setup = _new_setup.get()
    if not (setup and setup.prepared):
        wine.enforce_icu_data_files(app=app)

    logging.debug('> ICU data files installed')
    return accepted


@maintenance.changes_installation
def ensure_product_installed(app: App):
    app.installer_step_count += 1
    accepted = ensure_icu_data_files(app=app)
    app.checkpoint()
    app.installer_step += 1
    app.status(f"Ensuring {app.conf.faithlife_product} is installed…")

    try:
        installed_release = app.conf.installed_faithlife_product_release
    except Exception:
        logging.warning("Failed to determine the installed version. Proceeding with install.", exc_info=True)
        installed_release = None

    target_release = accepted.release

    if not app.is_installed() or (
        target_release is not None and not network.same_product_release(installed_release, target_release)
    ):
        wine.install_msi(app, accepted.artifact, target_release=target_release)

    # Clear installed version cache
    app.conf._installed_faithlife_product_release = None

    logging.debug(f"> {app.conf.logos_exe=}")


def ensure_config_file(app: App):
    app.installer_step_count += 1
    ensure_product_installed(app=app)
    app.installer_step += 1
    app.status("Ensuring config file is up-to-date…")

def ensure_launcher_executable(app: App):
    app.installer_step_count += 1
    ensure_config_file(app=app)
    app.installer_step += 1
    if constants.RUNMODE == 'binary':
        app.status(f"Copying launcher to {app.conf.install_dir}…")

        from . import updates

        launcher_exe = Path(app.conf.install_dir) / constants.BINARY_NAME
        copied = updates.copy_launcher(Path(sys.executable), launcher_exe)
        app._standalone_launcher_available = copied is not None
    else:
        app.status(
            "Running from source. Skipping launcher copy."
        )


def ensure_launcher_shortcuts(app: App):
    app.installer_step_count += 1
    ensure_launcher_executable(app=app)
    app.installer_step += 1
    app.status("Creating launcher shortcuts…")
    if ensure_login_handler(app) is not None:
        return
    if constants.RUNMODE == 'binary':
        if getattr(app, "_standalone_launcher_available", False):
            app.status("Creating launcher shortcuts…")
            create_launcher_shortcuts(app)
        else:
            app.status("This installation method manages its controller shortcuts")
    else:
        # This is done so devs can run this without it clobbering their install
        app.status(
            f"Runmode is '{constants.RUNMODE}'. Won't create desktop shortcuts",
        )


def ensure_login_handler(app: App):
    """Keep browser returns bound to the selected managed installation."""
    from . import controller_install, desktop

    identity = controller_install.identify()
    if identity.owner == "venv":
        selected = app.conf._overrides
        config = selected.config_destination or selected.config_path
        launcher = desktop.controller_launcher(identity)
        prefix = getattr(app.conf, 'wine_prefix', None)
        icon = Path(prefix).parent / 'logos-icon.png' if isinstance(prefix, str) else None
        if (desktop.url_handler_current(config, launcher, app.conf.logos_exe_windows_path)
                and desktop.product_entry_current(config, icon)):
            return desktop.Result(None, "committed")
        return create_launcher_shortcuts(app, identity=identity)
    return None


def install(app: App, *, setup=None):
    if not app.conf._raw.faithlife_product:
        app.conf.faithlife_product
    if not getattr(app.conf._raw, "faithlife_product_version", None):
        app.conf._change(faithlife_product_version=app.conf.faithlife_product_version)
    if not (getattr(app.conf._overrides, "install_dir", None) or app.conf._raw.install_dir):
        app.conf.install_dir
    with maintenance.installing(app):
        if setup is None:
            return _install(app)
        require_new_prefix(maintenance.current_context().prefix)
        if (app.conf.faithlife_product_release != setup.release
                or Path(app.conf.wine_binary).resolve(strict=True) != setup.artifact.path):
            raise maintenance.RecoveryRequired("The new setup selection changed before installation")
        token = _new_setup.set(setup)
        try:
            return _install(app)
        finally:
            _new_setup.reset(token)


def _install(app: App):
    """Entrypoint for installing"""
    app.installer_step = 1
    app.installer_step_count = 0
    try:
        wine.product_release(app.conf.faithlife_product_release)
        app.status('Installing…')
        ensure_launcher_shortcuts(app)
        app.status("Install Complete!", 100)
        # Trigger a config update event to refresh the UIs
        app._config_updated_event.set()
    finally:
        app.installer_step = 0
        app.installer_step_count = 0


def get_progress_pct(current, total):
    return round(current * 100 / total)


@maintenance.changes_installation
def create_wine_appimage_symlinks(app: App):
    if app.conf.wine_appimage_path is None:
        return
    source = Path(app.conf.wine_appimage_path).resolve(strict=True)
    from . import runtime_runners

    store = runtime_runners.RunnerStore()
    if source.is_relative_to(store.root):
        copy = next((c for c in store.inventory() if c.path == source and c.state == "published"), None)
        bindir = Path(app.conf.installer_binary_dir)
        links = [bindir / name for name in ("selected_wine.AppImage", "wine", "wine64", "wineserver")]
        if copy and all(link.is_symlink() and link.resolve(strict=True) == source for link in links):
            return
        raise maintenance.RecoveryRequired("Recheck the managed selection in Wine runners before changing its links")
    if source.parent.parent.parent.name == ".artifacts":
        accepted = artifacts.installed(source, "appimage")
    else:
        accepted = artifacts.import_local(
            source, Path(app.conf.installer_binary_dir),
            artifacts.ArtifactSpec("local:" + str(source), source.name, "appimage"),
        )
    runtime.activate(app, accepted)


def desktop_exec(arguments: list[str], *, accepts_url: bool = False) -> str:
    """Serialize argv using both Desktop Entry string and Exec escaping rules."""
    if not arguments or not arguments[0] or "=" in arguments[0]:
        raise ValueError("Desktop executable is missing or contains an equal sign")

    for argument in arguments:
        if any(ord(character) < 32 or ord(character) == 127 for character in argument):
            raise ValueError("Desktop arguments cannot contain control characters")

    # KDE's xdg-mime lookup does not resolve a quoted executable token.
    # Keep complex paths as arguments, also avoiding GIO's percent-token lookup.
    if any(character not in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_./+-"
           for character in arguments[0]):
        arguments = ["/usr/bin/env", "--", *arguments]

    quoted = [arguments[0]]
    for argument in arguments[1:]:
        escaped = argument.replace("%", "%%")
        for character in ("\\", '"', "`", "$"):
            escaped = escaped.replace(character, "\\" + character)
        quoted.append('"' + escaped.replace("\\", "\\\\") + '"')
    if accepts_url:
        quoted.append("%u")
    return " ".join(quoted)


def create_desktop_file(
    filename: str,
    app_name: str,
    exec_args: list[str],
    generic_name: str | None = None,
    comment: str | None = None,
    icon_path: str | Path | None = None,
    wm_class: str | None = None,
    additional_keywords: list[str] | None = None,
    mime_types: list[str] | None = None,
    terminal: Optional[bool] = None,
    accepts_url: bool = False,
):
    if Path(filename).name != filename or not filename.endswith(".desktop"):
        raise ValueError("Desktop filename must be a single desktop entry name")
    exec_cmd = desktop_exec(exec_args, accepts_url=accepts_url)
    contents = f"""[Desktop Entry]
Name={app_name}
Type=Application
Exec={exec_cmd}
Categories=Education;Spirituality;Languages;Literature;Maps;
Keywords=Logos;Bible;Wine;{";".join(additional_keywords or [])}
"""
    contents += f"Terminal={"true" if terminal is True else "false"}\n"
    if generic_name:
        contents += f"GenericName={generic_name}\n"
    if comment:
        contents += f"Comment={comment}\n"
    if icon_path:
        escaped_icon = str(icon_path).replace("\\", "\\\\")
        contents += f"Icon={escaped_icon}\n"
    if mime_types:
        contents += f"MimeType={";".join(mime_types)}\n"

    if wm_class:
        contents += f"StartupWMClass={wm_class}\n"
    else:
        contents += "StartupNotify=false\n"

    xdg_data_home = Path(constants.XDG_DATA_HOME)
    if not xdg_data_home.is_absolute():
        raise ValueError("Desktop data directory must be absolute")
    launcher_path = xdg_data_home / 'applications' / filename
    if launcher_path.parent.is_symlink():
        raise ValueError("Desktop applications directory cannot be a symlink")
    launcher_path.parent.mkdir(parents=True, exist_ok=True)

    logging.info(f"Creating desktop launcher at {launcher_path}.")
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", dir=launcher_path.parent, delete=False) as target:
            temporary = Path(target.name)
            target.write(contents)
        temporary.chmod(0o755)
        os.replace(temporary, launcher_path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return launcher_path


@maintenance.uses_installation
def create_launcher_shortcuts(app: App, *, identity=None):
    from . import controller_install, desktop, product_icon

    identity = identity or controller_install.identify()
    if identity.owner == "venv":
        launcher = desktop.controller_launcher(identity)
    elif constants.RUNMODE == 'binary':
        launcher = [str(Path(app.conf.install_dir) / constants.BINARY_NAME)]
    elif constants.RUNMODE == 'script':
        launcher = desktop.controller_launcher(identity)
    else:
        raise ValueError(f'Unsupported desktop launcher mode: {constants.RUNMODE}')

    selected = app.conf._overrides
    config = selected.config_destination or selected.config_path
    desktop_exec(launcher)
    plan = None
    try:
        plan = desktop.preview(config, launcher, product=app.conf.faithlife_product,
                               windows_executable=app.conf.logos_exe_windows_path,
                               product_icon=product_icon.ensure(app))
        result = desktop.adopt(plan)
    except (OSError, ValueError, maintenance.MaintenanceError) as error:
        journal = plan.journal if plan is not None else None
        result = desktop.Result(journal, 'incomplete', (f'Desktop integration needs attention: {error}',))
    for issue in result.issues:
        logging.warning(issue)
    return result
