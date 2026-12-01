"""Terminal input must not interrupt settlement of an owned offline inspection."""

import os
import pty
import json
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from logos_desktop import maintenance, runtime_commands


class InspectionInputTests(unittest.TestCase):
    def test_catalog_queries_work_before_setup_and_leave_the_profile_absent(self):
        from logos_desktop import commands, main

        directory = Path(self.enterContext(TemporaryDirectory()))
        profile = directory / "absent.json"
        parser = main.get_parser()

        def query(*args):
            options = parser.parse_args(["-c", str(profile), "--json", *args])
            with redirect_stdout(StringIO()) as output:
                self.assertEqual(commands.dispatch(options), 0)
            return json.loads(output.getvalue())

        runner = query("--runtime-stacks")["stacks"][0]["runner"]
        self.assertEqual(query("--runtime-runner-details", runner)["runner"], runner)
        with self.assertRaisesRegex(maintenance.MaintenanceError, "Configuration is missing"):
            query("--runtime-trial-status")
        self.assertFalse(profile.exists())

    def test_launch_checks_live_build_and_negative_evidence_before_preparation(self):
        from tests.test_runtime_stacks import document, evidence

        data = document()
        evidence(data, "known-affected")
        catalog = runtime_commands.runtime_stacks.parse(json.dumps(data).encode())
        stack = catalog.stacks[data["stacks"][0]["id"]]
        prefix = Path(self.enterContext(TemporaryDirectory()))
        product = prefix / "drive_c/Logos"
        (product / "System").mkdir(parents=True)
        (product / "Logos.exe").touch()
        (prefix / "user.reg").touch()
        context = maintenance.Context(prefix, prefix.parent, "Logos")
        for build, reason in (("1.2.3.4", "installed product build"), (stack.product_build, "Known-affected")):
            (product / "System/Logos.deps.json").write_text(json.dumps({"libraries": {"Logos/" + build: {}}}))
            with (patch.object(runtime_commands, "managed_candidate") as prepare,
                  self.assertRaisesRegex(maintenance.RecoveryRequired, reason)):
                runtime_commands.start_trial(context, Mock(), catalog, stack.id, owner=Mock())
            prepare.assert_not_called()

    def test_terminal_launch_exit_code_preserves_operation_report(self):
        args = Mock(json=False, assume_yes=False)
        for action, result, code in (("trial", "failed", 1), ("trial", "unknown", 1),
                                     ("trial", "cancelled", 1), ("trial", "pending", 0),
                                     ("trial_status", "failed", 0)):
            report = {"operation": "inspection", "result": result}
            with patch.object(runtime_commands, "execute", return_value=report), redirect_stdout(StringIO()) as output:
                self.assertEqual(runtime_commands.dispatch(action, args, Mock()), code)
            self.assertEqual(json.loads(output.getvalue()), {"schema": 1, **report})

    def test_terminal_experimental_opt_in_binds_target_and_preserves_trial_choice(self):
        conf = Mock()
        context = Mock()
        target = next(iter(runtime_commands.runtime_stacks.bundled().stacks))
        with (patch.object(maintenance.Context, "from_app", return_value=context),
              patch.object(runtime_commands, "apply_stack") as apply):
            with self.assertRaisesRegex(maintenance.MaintenanceError, "not confirmed"):
                runtime_commands.execute("apply", target, conf, experimental=True, confirm=lambda _: "yes")
            apply.assert_not_called()
            confirm = Mock(return_value="experimental " + target)
            runtime_commands.execute("apply", target, conf, experimental=True, skip_trial=True, confirm=confirm)
            args, options = apply.call_args
            self.assertEqual((args[0], args[1], args[3], args[4], args[5]), (context, conf, target, confirm, True))
            self.assertEqual(options, {"experimental": True})

    def test_open_terminal_can_remain_idle_then_restart_and_retry_normal_stop(self):
        master, slave = pty.openpty()
        self.addCleanup(os.close, master)
        terminal = self.enterContext(os.fdopen(slave, 'r'))
        recovery = Mock()
        recovery.status.return_value = {'point': 'old'}

        def inspect(*, observe, status):
            record = {'id': 'copy', 'worker': {'phase': 'running'}, 'restarts': 0}
            status(record)
            recovery.restart_helper.assert_not_called()
            os.write(master, b'restart\n')
            status(record)
            recovery.restart_helper.assert_called_once_with('inspection-copy')
            status(dict(record, restarts=1))
            os.write(master, b'stop\n')
            status(record)
            recovery.stop_helper.assert_called_once_with('inspection-copy')
            os.write(master, b'stop\n')
            status(dict(record, worker={'phase': 'unknown'}))
            self.assertEqual(recovery.stop_helper.call_count, 2)
            raise maintenance.RecoveryRequired('Unknown helper settlement')

        recovery.inspect_generation.side_effect = inspect
        confirm = Mock()
        with patch.object(runtime_commands.sys, 'stdin', terminal), self.assertRaises(maintenance.RecoveryRequired):
            runtime_commands.inspect_point(recovery, 'old', confirm)
        confirm.assert_not_called()
