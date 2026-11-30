"""Exercise host-owned installation decisions over a real paired HTTP session."""

import http.client
import json
import threading
import time
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from mariana.install_prompt_context import current_install_prompt
from mariana.web_session import serve_session


class PairedInstallPromptTest(unittest.TestCase):
    def exercise(self, answer, *, revoke=False, choose_folders=False):
        invitation = []
        opened = threading.Event()
        reviewing = threading.Event()
        allow_answer = threading.Event()
        installing = threading.Event()
        finish_install = threading.Event()
        errors = []
        local = []
        commands = []
        receipts = []
        requests = []
        owner = threading.get_ident()
        private_folder = str(Path.home() / "private operator folder")

        def launch(url):
            invitation.append(url)
            opened.set()

        def prompt(message):
            self.assertEqual(threading.get_ident(), owner)
            requests.append(message)
            if choose_folders and len(requests) == 1:
                return private_folder
            reviewing.set()
            self.assertTrue(allow_answer.wait(4))
            return answer

        def dispatch(command):
            self.assertEqual(command, "dj mixxx")
            hooks = current_install_prompt()
            self.assertIsNotNone(hooks)
            if choose_folders:
                chosen = hooks.read("Choose the package folder: ")
                self.assertEqual(chosen, private_folder)
                question = f"Install Mixxx using {chosen}? [y/N] "
            else:
                question = "Install Mixxx and open it? [y/N] "
            if hooks.confirm(question):
                commands.append("install")
                hooks.progress("Installing Mixxx.")
                installing.set()
                self.assertTrue(finish_install.wait(4))
                commands.append("launch")
                hooks.finish("Mixxx opened.", ok=True)
            else:
                hooks.finish("Mixxx setup cancelled.", ok=False)

        def client():
            port = token = None

            def post(route, data=None):
                connection = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
                try:
                    connection.request("POST", "/api/" + route, json.dumps(data or {}), headers={
                        "Origin": f"http://127.0.0.1:{port}", "Content-Type": "application/json",
                        "Authorization": "Bearer " + token,
                    })
                    response = connection.getresponse()
                    body = json.loads(response.read())
                    self.assertNotIn("private operator folder", str(body))
                    return response.status, body
                finally:
                    connection.close()

            try:
                self.assertTrue(opened.wait(4))
                address = urlparse(invitation[0])
                port = address.port
                token = parse_qs(address.fragment)["pair"][0]
                status, paired = post("pair")
                self.assertEqual(status, 200)
                token = paired["token"]
                self.assertEqual(post("command", {"command": "dj mixxx"})[0], 202)
                self.assertTrue(reviewing.wait(4))
                self.assertIn("terminal", post("state")[1]["job"]["progress"])
                self.assertEqual(post("command", {"command": "yes"})[0], 409)
                if choose_folders:
                    self.assertEqual(post("command", {"command": private_folder})[0], 409)
                if revoke:
                    self.assertEqual(post("revoke")[0], 200)
                allow_answer.set()
                if answer == "yes" and not revoke:
                    self.assertTrue(installing.wait(4))
                    self.assertEqual(post("state")[1]["job"]["progress"], "Installing Mixxx.")
                    finish_install.set()
                deadline = time.monotonic() + 4
                while time.monotonic() < deadline:
                    job = post("state")[1]["job"]
                    if job["state"] == "done":
                        receipts.append((job["ok"], job["output"]))
                        break
                    time.sleep(.01)
            except BaseException as error:
                errors.append(error)
            finally:
                allow_answer.set()
                finish_install.set()
                if port and token:
                    post("close")

        browser = threading.Thread(target=client, daemon=True)
        browser.start()
        serve_session(assets=Path(__file__).resolve().parents[1] / "web/player", catalog=[], project=dict,
                      dispatch=dispatch, available=lambda: not errors, open_browser=launch, read=prompt,
                      write=local.append, trusted=True, share_output=choose_folders)
        browser.join(5)
        self.assertFalse(browser.is_alive())
        self.assertFalse(errors, errors)
        self.assertIsNone(current_install_prompt())
        if choose_folders:
            self.assertEqual(requests, ["Choose the package folder: ", f"Install Mixxx using {private_folder}? [y/N] "])
        else:
            self.assertEqual(requests, ["Install Mixxx and open it? [y/N] "])
        return commands, receipts, local

    def test_approved_browser_session_needs_separate_local_yes(self):
        commands, receipts, local = self.exercise("yes")
        self.assertEqual(commands, ["install", "launch"])
        self.assertEqual(receipts, [(True, "Mixxx opened.")])
        self.assertIn("Installing Mixxx.", local)

    def test_enter_declines_and_session_is_usable(self):
        commands, receipts, _ = self.exercise("")
        self.assertEqual(commands, [])
        self.assertEqual(receipts, [(False, "Mixxx setup cancelled.")])

    def test_revoke_while_host_is_deciding_ignores_late_yes(self):
        commands, receipts, _ = self.exercise("yes", revoke=True)
        self.assertEqual(commands, [])
        self.assertEqual(receipts, [(False, "Mixxx setup cancelled.")])

    def test_folder_choice_and_confirmation_stay_private_with_output_sharing(self):
        commands, receipts, _ = self.exercise("yes", choose_folders=True)
        self.assertEqual(commands, ["install", "launch"])
        self.assertEqual(receipts, [(True, "Mixxx opened.")])

    def test_revoke_during_folder_review_cancels_late_host_approval(self):
        commands, receipts, _ = self.exercise("yes", choose_folders=True, revoke=True)
        self.assertEqual(commands, [])
        self.assertEqual(receipts, [(False, "Mixxx setup cancelled.")])
