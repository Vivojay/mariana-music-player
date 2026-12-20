"""Exercise the native DJ command and the paired terminal without changing installed software."""

import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType
from unittest.mock import Mock, patch

import main
from mariana import dj, external_app_setup, studio_jobs
from mariana.web_session import serve_session


class MixxxWizardCommands(unittest.TestCase):
    def setUp(self):
        temporary = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(temporary)
        self.executable = self.root / 'Mixxx DJ' / 'mixxx.exe'
        self.session = dj.DJSession(self.root / 'recordings')
        self.enterContext(patch.object(main, '_DJ_SESSION', self.session))
        self.enterContext(patch.object(main, 'visible', True))
        self.tty = self.enterContext(patch.object(main.sys.stdin, 'isatty', return_value=True))
        self.enterContext(patch.object(main, 'SAY'))
        self.enterContext(patch.object(main, 'IPrint'))
        self.find = self.enterContext(patch.object(dj, 'find_external_app', return_value=None))
        self.plan = self.enterContext(patch.object(external_app_setup, 'external_app_install_plan'))
        self.plan.return_value = external_app_setup.InstallPlan('mixxx', 'WinGet', 'Install Mixxx using WinGet')
        self.install = self.enterContext(patch.object(external_app_setup, 'install_external_app', return_value=self.executable))
        self.spawn = self.enterContext(patch.object(dj.subprocess, 'Popen'))
        self.answer = self.enterContext(patch.object(main, 'input', create=True, return_value='yes'))

        self.job = studio_jobs.StudioJob()
        self.enterContext(patch.object(studio_jobs, 'mixxx', self.job))
        self.addCleanup(self.cleanup_job)

    def cleanup_job(self):
        if self.job.thread and self.job.thread.is_alive():
            self.job.respond()
            self.wait_for_job()

    def wait_for_job(self):
        if self.job.thread:
            self.job.thread.join(5)
            self.assertFalse(self.job.thread.is_alive(), "Mock installer did not finish")

    def run_external(self):
        # Only the test waits. Keep the wizard mocks and session alive until the worker finishes.
        main.process('dj mixxx external')
        self.wait_for_job()

    def assert_launched(self):
        self.spawn.assert_called_once()
        self.assertEqual([str(item) for item in self.spawn.call_args.args[0]], [str(self.executable)])
        self.assertIs(main._DJ_SESSION, self.session)

    def test_external_rejects_extra_arguments_before_setup(self):
        with self.assertRaisesRegex(ValueError, "no additional arguments"):
            main.dj_command(["MiXxX", "External", "unexpected"])
        self.find.assert_not_called()
        self.plan.assert_not_called()
        self.install.assert_not_called()
        self.spawn.assert_not_called()

    def test_installed_mixxx_launches_immediately(self):
        self.find.return_value = self.executable
        self.run_external()
        self.assert_launched()
        self.plan.assert_not_called()
        self.answer.assert_not_called()
        self.install.assert_not_called()

    def test_yes_installs_then_runs_original_command_once(self):
        events = []

        def answer(*_):
            events.append('yes')
            return 'yes'

        def install(plan, progress):
            self.assertIs(plan, self.plan.return_value)
            events.append('install')
            progress('Installing Mixxx')
            return self.executable

        self.answer.side_effect = answer
        self.install.side_effect = install
        self.spawn.side_effect = lambda *args, **kwargs: events.append('launch')
        self.run_external()
        self.assertEqual(self.job.status(), 'finished')
        self.assertEqual(events, ['yes', 'install', 'launch'])
        self.assert_launched()

    def test_decline_keeps_decks_and_allows_new_request(self):
        self.answer.side_effect = ['no', 'yes']
        self.run_external()
        self.install.assert_not_called()
        self.spawn.assert_not_called()
        self.assertIs(main._DJ_SESSION, self.session)
        self.run_external()
        self.install.assert_called_once()
        self.assert_launched()

    def test_install_failure_can_retry_without_reopening_session(self):
        self.install.side_effect = [external_app_setup.ExternalAppError('Package manager unavailable.'), self.executable]
        self.run_external()
        self.assertEqual(self.job.status(), 'failed')
        self.spawn.assert_not_called()
        self.assertIs(main._DJ_SESSION, self.session)
        self.run_external()
        self.assertEqual(self.job.status(), 'finished')
        self.assertEqual(self.install.call_count, 2)
        self.assert_launched()

    def test_custom_paths_are_reviewed_before_install_and_launch(self):
        self.enterContext(patch.object(external_app_setup, 'folder_options', return_value=(True, True)))
        self.enterContext(patch.object(external_app_setup, 'folder_install_description', return_value='Verified MSI'))
        downloads = self.root / 'DJ downloads'
        application = self.root / 'My apps' / 'Mixxx'
        self.answer.side_effect = ['folders', f'"{downloads}"', f"'{application}'", 'YES']
        self.run_external()
        questions = [call.args[0] for call in self.answer.call_args_list]
        self.assertIn('[y/N/folders]', questions[0])
        self.assertIn('Verified MSI', questions[-1])
        self.assertIn(str(downloads), questions[-1])
        self.assertIn(str(application), questions[-1])
        self.assertEqual(self.install.call_args.kwargs['download_dir'], downloads)
        self.assertEqual(self.install.call_args.kwargs['install_dir'], application)
        self.assertFalse(downloads.exists())
        self.assertFalse(application.exists())
        self.assert_launched()

    def test_custom_cancel_final_review_never_writes_or_launches(self):
        self.enterContext(patch.object(external_app_setup, 'folder_options', return_value=(True, True)))
        self.enterContext(patch.object(external_app_setup, 'folder_install_description', return_value='Verified MSI'))
        folder = self.root / 'uncreated'
        self.answer.side_effect = ['custom', str(folder), '', '']
        self.run_external()
        self.assertFalse(folder.exists())
        self.install.assert_not_called()
        self.spawn.assert_not_called()

    def test_back_or_cancel_folder_input_never_assumes_consent(self):
        self.enterContext(patch.object(external_app_setup, 'folder_options', return_value=(True, True)))
        self.answer.side_effect = ['folders', '', 'back', 'cancel']
        self.run_external()
        self.install.assert_not_called()
        self.spawn.assert_not_called()
        self.assertIn('Package download folder', self.answer.call_args.args[0])

    def test_headless_browse_and_invalid_input_offer_another_attempt(self):
        from mariana import install_prompt_context as prompt
        self.enterContext(patch.object(external_app_setup, 'folder_options', return_value=(True, False)))
        self.enterContext(patch.object(external_app_setup, 'folder_install_description', return_value='Managed package'))
        self.enterContext(patch.object(prompt, '_browse_folder', side_effect=ValueError('Type the full path.')))
        self.answer.side_effect = ['folders', 'browse', 'relative', str(self.root), 'yes']
        self.run_external()
        questions = [call.args[0] for call in self.answer.call_args_list]
        self.assertIn('Type the full path', questions[2])
        self.assertIn('Enter the full path', questions[3])
        self.assertEqual(self.install.call_args.kwargs['download_dir'], self.root)
        self.assertNotIn('install_dir', self.install.call_args.kwargs)
        self.assert_launched()

    def test_windows_browse_cancel_reopens_prompt_then_native_selection_is_reviewed(self):
        from mariana import install_prompt_context as prompt
        self.enterContext(patch.object(external_app_setup, 'folder_options', return_value=(False, True)))
        self.enterContext(patch.object(external_app_setup, 'folder_install_description', return_value='App location'))
        tk = ModuleType('tkinter')
        tk.Tk = Mock()
        tk.filedialog = Mock()
        selected = self.root / 'DJ application folder'
        selected.mkdir()
        tk.filedialog.askdirectory.side_effect = ['', str(selected)]
        self.enterContext(patch.dict(sys.modules, {'tkinter': tk, 'tkinter.filedialog': tk.filedialog}))
        self.enterContext(patch.object(prompt.sys, 'platform', 'win32'))
        self.answer.side_effect = ['folders', 'browse', 'browse', 'y']
        self.run_external()
        self.assertEqual(tk.filedialog.askdirectory.call_count, 2)
        self.assertEqual(tk.Tk.return_value.destroy.call_count, 2)
        self.assertEqual(self.install.call_args.kwargs['install_dir'], selected)
        self.assertNotIn('download_dir', self.install.call_args.kwargs)
        self.assert_launched()

    def test_manager_with_fixed_locations_only_offers_defaults(self):
        self.enterContext(patch.object(external_app_setup, 'folder_options', return_value=(False, False)))
        self.answer.return_value = 'n'
        self.run_external()
        self.answer.assert_called_once()
        self.assertIn('configured folders', self.answer.call_args.args[0])
        self.assertIn('[y/N]', self.answer.call_args.args[0])
        self.install.assert_not_called()
        self.spawn.assert_not_called()

    def test_fullscreen_terminal_prompts_its_own_host(self):
        host = Mock()
        host.prompt.return_value = 'Y'
        self.tty.return_value = False
        with patch('mariana.terminal_io.current_session', return_value=host):
            self.run_external()
        host.prompt.assert_called_once()
        self.answer.assert_not_called()
        self.assert_launched()

    def test_unattended_command_cannot_approve_an_install(self):
        self.tty.return_value = False
        self.run_external()
        self.answer.assert_not_called()
        self.install.assert_not_called()
        self.spawn.assert_not_called()

    def test_invalid_deck_and_active_recording_do_not_offer_installation(self):
        with self.assertRaisesRegex(ValueError, 'Choose deck A or B'):
            main.dj_command(['seek', 'Z', '5'])
        self.session.recording = Mock()
        with self.assertRaisesRegex(ValueError, 'Finish the current DJ recording'):
            main.dj_command(['mixxx', 'external'])
        self.find.assert_not_called()
        self.plan.assert_not_called()
        self.answer.assert_not_called()
        self.install.assert_not_called()
        self.spawn.assert_not_called()

    def test_paired_terminal_can_install_and_continue_using_same_session(self):
        commands = iter(['dj mixxx external', 'dj status', 'web close'])
        dispatched = []

        def dispatch(line):
            dispatched.append(line)
            return main.process(line)

        serve_session(assets=Path(__file__).resolve().parents[1] / 'web' / 'player', catalog=[],
                      project=dict, dispatch=dispatch, available=lambda: True, open_browser=lambda _: None,
                      read=lambda _: 'yes', terminal_read=lambda *_: (True, next(commands)), write=lambda _: None)
        self.wait_for_job()
        self.assertEqual(dispatched, ['dj mixxx external', 'dj status'])
        self.install.assert_called_once()
        self.assert_launched()
