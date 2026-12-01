"""Interactive Wine runner actions for the graphical controller."""

from contextlib import ExitStack
from pathlib import Path
import uuid

from logos_desktop import artifacts, constants, maintenance, runtime_commands, runtime_recovery
from logos_desktop import runtime_runners, runtime_stacks, runtime_trials
from .bridge import Result


def inspect_offline(app, recovery, cancel, *, newer=False):
    with ExitStack() as prompts:
        pending = key = None
        requested = ""

        def progress(record):
            nonlocal pending, key, requested
            worker = record["worker"]
            if cancel.is_set() or not worker:
                prompts.close()
                return
            unknown = worker["phase"] == "unknown" or record["result"] == "unknown"
            state = (worker["phase"], record["restarts"], worker["reason"], record["result"], record["reason"])
            if state != key:
                prompts.close()
                pending = None
                key = state
                if unknown:
                    reason = worker["reason"] or record["reason"]
                    message = f"Still running or unknown: {reason}. Keep the copy and its recovery point."
                    choices = ["Retry normal shutdown", "Recheck status"]
                elif worker["phase"] == "running" and requested != "stop":
                    message = ("Open Library, a resource and a document. Then restart this offline copy."
                               if not record["restarts"] else "Reopen the document after restart, then end inspection.")
                    if newer:
                        message += r" To keep text, export it in Logos to C:\M4Export as a .txt file."
                    choices = ["End inspection"] if record["restarts"] else ["Restart copy", "End inspection"]
                else:
                    return
                pending = prompts.enter_context(app.pending_prompt(message, choices))
            if pending is None or not pending.done.is_set():
                return
            choice = pending.answer
            prompts.close()
            pending = None
            helper = "inspection-" + record["id"]
            if choice == "Restart copy":
                recovery.restart_helper(helper)
                requested = "restart"
            elif choice == "Recheck status":
                key = None
            else:
                recovery.stop_helper(helper)
                requested = "stop"
                if unknown:
                    key = None

        def observe():
            prompts.close()
            return {key: app.approve(f"Did you verify {key} in this offline copy?")
                    for key in ("library", "resource", "documents", "restart")}

        record = recovery.inspect_generation(newer=newer, observe=observe, status=progress, stop=cancel)
        if newer:
            export_dir = recovery.root / ("inspection-" + record["id"]) / "prefix/drive_c/M4Export"
            names = sorted(path.name for path in export_dir.glob("*.txt") if path.is_file())
            if names and app.approve("Copy an exported text document out of this offline inspection?"):
                name = app.ask("Choose the document you exported.", names)
                folder = app.ask("Choose a separate destination folder. Existing files are preserved.",
                                 [constants.PROMPT_OPTION_DIRECTORY])
                recovery.export_file(record["id"], name, Path(folder) / name)
        return record


def act(app, cancel, action, row, view, retries, *, import_path=None):
    if view.profile != app.conf.config_file_path:
        raise maintenance.MaintenanceError("The profile changed. Reopen Wine runners.")
    if app.conf._overrides.assume_yes and action not in ("download", "retry"):
        raise maintenance.MaintenanceError("Reopen without --assume-yes to review this runtime change.")
    store = runtime_runners.RunnerStore()
    catalog = runtime_stacks.bundled()
    app.checkpoint()
    if action == "import":
        if import_path is None:
            raise maintenance.MaintenanceError("Choose a local Wine AppImage to import")
        operation = store.import_file(Path(import_path), catalog, cancel=cancel)
        return Result(store.operation(operation)["result"], "Imported verified bytes. Your selection is unchanged.")
    if action in ("download", "retry"):
        runner = catalog.runners[row.runner]
        operation = str(uuid.uuid4())
        key = (view.profile, runner.id)

        def progress(_operation, message, fraction):
            app.status(f"{runner.version}: {message}", fraction)

        try:
            if action == "retry":
                store.retry(retries.get(key) or row.operation, runner,
                            new_operation_id=operation, cancel=cancel, status=progress)
            else:
                store.download(runner, operation_id=operation, cancel=cancel, status=progress)
        except Exception:
            try:
                record = store.operation(operation)
            except (KeyError, OSError, maintenance.MaintenanceError, artifacts.ArtifactError, ValueError):
                # Admission can fail before this transfer has an operation record.
                pass
            else:
                if record["result"] in ("failed", "cancelled"):
                    retries[key] = operation
                if record["result"] == "cancelled":
                    return Result("cancelled", "Download cancelled. The current Wine selection is unchanged.")
            raise
        retries.pop(key, None)
        return Result("succeeded", f"Downloaded {runner.version}. The current Wine selection is unchanged.")
    if action == "cancel_transfer":
        record = store.operation(row.operation)
        if record["runner"] != row.runner:
            raise maintenance.MaintenanceError("Download identity changed. Recheck status.")
        result = store.cancel_download(row.operation)
        return Result("succeeded", f"Download: {result}. Recheck status before retrying.")
    if action == "remove":
        selected = Path(app.conf.config_file_path)
        store.discover_profiles(selected if selected.exists() or view.install else None)
        reasons = store.removal_reasons(row.digest)
        if reasons:
            raise maintenance.RecoveryRequired("Remove download blocked: " + ", ".join(reasons))
        app.approve_or_exit(f"Remove the unused {row.version} download?", f"Remove {row.size:,} bytes.")
        app.checkpoint()
        store.remove(row.generation)
        return Result("succeeded", "Removed the unused download.")

    context = maintenance.Context.from_app(app, prompt=False)
    if (view.install and str(context.install) != view.install
            or view.profile_digest and artifacts.regular_hash(view.profile) != view.profile_digest):
        raise maintenance.RecoveryRequired("The selected installation changed. Recheck its status before continuing.")
    if action in ("try", "apply", "skip"):
        if not row.stack or row.affected:
            raise maintenance.RecoveryRequired("No eligible stack for this Logos build")
        if action == "try":
            app.approve_or_exit("Start an offline trial?", "Close Logos and its indexer. "
                                "The original stays reserved while you use the temporary copy.")
            def progress(phase, measured):
                message = "Offline trial: " + phase.replace("-", " ")
                if isinstance(measured, dict) and measured.get("total"):
                    message += f" ({measured['bytes']:,} of {measured['total']:,} bytes)"
                app.status(message)

            report = runtime_commands.start_trial(context, app.conf, catalog, row.stack,
                                                  owner=app._instance_session, cancel=cancel, checkpoint=app.checkpoint,
                                                  progress=progress)
            outcome = report["result"] if report["phase"] in ("ended", "conflict") else "succeeded"
            return Result(outcome, f"Trial: {report['phase']} ({report['reason']}).")
        skip = action == "skip"
        trial = runtime_trials.startup_status(context.prefix) if skip else None
        reason = (f"Latest trial: {trial['phase']} ({trial['result']}, {trial['reason']})." if trial else
                  "No successful trial is being used for this change.")
        message = (reason + " You chose to skip the trial checklist. " if skip else "")
        experimental = any(c.experimental for c in row.choices if c.stack == row.stack)
        if experimental:
            app.approve_or_exit("Apply this experimental candidate?", "Project testing is incomplete.")
        message += "Verify a whole-installation recovery point and inspect the old version offline first."
        runtime_commands.apply_stack(
            context, app.conf, catalog, row.stack,
            lambda question: "yes" if app.approve(question.partition("?")[0] + "?") else "no", skip,
            owner=app, inspect=lambda recovery: inspect_offline(app, recovery, cancel),
            acknowledge=lambda: app.approve_or_exit(f"Apply {row.version} to the original installation?", message),
            experimental=experimental)
        return Result("succeeded", "Wine applied. Your complete recovery point is retained.")

    service = runtime_recovery.Recovery(context)
    record = service.status()
    expected = view.recovery
    if (record["id"], record["point"] or "", record["phase"]) != (expected.operation, expected.point, expected.phase):
        raise maintenance.RecoveryRequired("The active recovery changed. Recheck its status.")
    if action == "keep":
        app.approve_or_exit("Keep the current installation and leave apply?")
        service.keep_current(expected_revision=record["revision"])
    elif action == "feedback":
        service.record_local_feedback(expected.point)
        return Result("succeeded", "Saved your local observation. Recovery and project evidence are unchanged.")
    elif action in ("inspect", "newer"):
        inspect_offline(app, service, cancel, newer=action == "newer")
    elif action == "return":
        confirmation = service.return_confirmation()
        app.approve_or_exit(confirmation["message"])
        app.checkpoint()
        if record["phase"] in runtime_recovery.RETURN_PHASES:
            service.reconcile_return(confirmation)
        else:
            service.return_prefix(confirmation)
        service.rebind_restored(app)
    elif action == "resume":
        service.rebind_restored(app)
        confirmation = service.resume_confirmation()
        app.approve_or_exit(confirmation["message"])
        app.checkpoint()
        service.resume_online(confirmation, retained_work_acknowledged=True)
    else:
        raise ValueError("Unknown runtime action")
    return Result("succeeded", "Recovery action completed. Recheck the active generation.")
