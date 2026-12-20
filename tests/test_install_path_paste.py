"""Cover folder paths pasted directly at the host's installation consent prompt."""

import tempfile
import unittest
from pathlib import Path, PureWindowsPath
from unittest.mock import Mock, patch

from mariana import external_app_setup, install_prompt_context


class UncreatedWindowsFolder(PureWindowsPath):
    """Use Windows drive and separator rules without accessing the user's D drive."""

    def exists(self):
        return False

    def is_dir(self):
        return False


class InstallPathPasteTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.base = Path(directory)
        self.candidate = self.base / 'Demo User' / 'mariana-installations-directory-deletable'
        self.downloads = self.base / 'Saved Packages'
        self.plan = external_app_setup.InstallPlan('mixxx', 'Windows Installer', 'Install Mixxx')

    def review(self, *answers, supports=(True, True)):
        reader = Mock(side_effect=answers)
        with patch.object(external_app_setup, 'folder_options', return_value=supports):
            result = install_prompt_context.review_install(self.plan, 'Mixxx', reader)
        questions = [call.args[0] for call in reader.call_args_list]
        self.assertEqual(len(questions), len(answers), 'The host wizard stopped before the operator finished.')
        self.assertEqual(list(self.base.iterdir()), [], 'Reviewing folders must not create them.')
        return result, questions

    def test_reported_windows_transcript_with_and_without_quotes(self):
        path = r'D:\Demo User\mariana-installations-directory-deletable'
        for value in (path, f'"{path}"', f"'{path}'"):
            with self.subTest(value=value), patch.object(install_prompt_context, 'Path', UncreatedWindowsFolder):
                result, questions = self.review(value, 'install', '', 'y')
                self.assertEqual(result, {'install_dir': UncreatedWindowsFolder(path)})
                self.assertIn(path, questions[-1])
                self.assertIn('default', questions[-1].casefold())

    def test_download_path_and_separate_install_path_are_both_reviewed(self):
        result, questions = self.review(str(self.downloads), 'download', str(self.candidate), 'yes')
        self.assertEqual(result, {'download_dir': self.downloads, 'install_dir': self.candidate})
        for path in result.values():
            self.assertIn(str(path), questions[-1])

    def test_both_roles_with_one_path(self):
        result, questions = self.review(f'"{self.candidate}"', 'both', 'YES')
        self.assertEqual(result, {'download_dir': self.candidate, 'install_dir': self.candidate})
        self.assertIn(str(self.candidate), questions[-1])

    def test_only_supported_role_goes_straight_to_review(self):
        for role, supports in (('download_dir', (True, False)), ('install_dir', (False, True))):
            with self.subTest(role=role):
                result, questions = self.review(str(self.candidate), 'y', supports=supports)
                self.assertEqual(result, {role: self.candidate})
                self.assertIn(str(self.candidate), questions[-1])

    def test_incorrect_words_reprompt_at_each_decision(self):
        result, questions = self.review('foldres', str(self.candidate), 'instlal', 'both', 'yees', 'y')
        self.assertEqual(result, {'download_dir': self.candidate, 'install_dir': self.candidate})
        self.assertIn('folder', questions[1].casefold())
        self.assertIn('install', questions[3].casefold())
        self.assertIn(str(self.candidate), questions[-1])

    def test_decline_or_disconnect_at_either_stage_never_approves(self):
        for reply in (None, '', 'cancel'):
            with self.subTest(reply=reply):
                self.assertIsNone(self.review(str(self.candidate), reply)[0])
                self.assertIsNone(self.review(str(self.candidate), 'both', reply)[0])
        self.assertIsNone(self.review(str(self.candidate), 'both', 'n')[0])

    def test_back_changes_role_without_reusing_discarded_folder_choices(self):
        result, _ = self.review(str(self.candidate), 'both', 'back', 'download', 'back', 'install', '', 'y')
        self.assertEqual(result, {'install_dir': self.candidate})
        result, _ = self.review(str(self.candidate), 'back', 'y', supports=(True, False))
        self.assertEqual(result, {})

    def test_managed_locations_explain_limit_and_allow_defaults(self):
        result, questions = self.review(str(self.candidate), 'yes', supports=(False, False))
        self.assertEqual(result, {})
        self.assertIn('folder', questions[1].casefold())

    def test_existing_folders_keyword_still_works(self):
        result, _ = self.review('folders', '', str(self.candidate), 'y')
        self.assertEqual(result, {'install_dir': self.candidate})
