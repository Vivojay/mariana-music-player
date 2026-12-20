"""Offline device approval, persistence and orderly adapter shutdown."""

import hashlib
import io
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, patch

from mariana import paired_transport as transport
from mariana import paired_trust as trust
from mariana.paired_trust import PairingError


class PairedApproval(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.path = self.folder / "devices.json"
        self.credentials = Mock()
        self.store = trust.TrustStore(self.path)
        self.service = trust.PairedReadOnlyService(self.store)
        self.identifier = "a" * 32
        self.token = "x" * 43

    def test_closed_service_and_empty_request_never_reauthorize(self):
        with self.assertRaises(PairingError):
            self.service.poll("invalid", self.token)
        with self.assertRaises(PairingError):
            self.service.reject(self.identifier)
        secret, _ = self.service.invitation()
        self.service.close()
        for method, args in ((self.service.poll, (self.identifier, self.token)),
                             (self.service.reject, (self.identifier,)), (self.service.invitation, ()),
                             (self.service.request, (secret, self.token, "Test")),
                             (self.service.status, (self.identifier, self.token))):
            with self.subTest(method=method), self.assertRaisesRegex(PairingError, "stopped"):
                method(*args)

    def test_unfinished_request_is_released_on_verification_failure(self):
        secret, _ = self.service.invitation()

        def interrupted(*args):
            self.service.close()
            raise PairingError("Interrupted")

        with patch.object(trust, "token_digest", side_effect=interrupted), self.assertRaisesRegex(PairingError, "Interrupted"):
            self.service.request(secret, self.token, "Test")
        self.service.activate()
        self.assertEqual(self.service.pending(), [])

    def test_state_validation_preserves_prior_trust(self):
        for identifier, digest, now in (("bad", "a" * 64, 1), (self.identifier, "", 1), (self.identifier, "1" * 64, True)):
            with self.assertRaises(PairingError):
                self.store.approve(identifier, "Test", digest, now=now)
        with self.assertRaises(PairingError):
            self.store.revoke(self.identifier)
        self.assertFalse(self.path.exists())
        trust._atomic_document(self.path, {"schema_version": trust.TRUST_SCHEMA_VERSION, "devices": {self.identifier: []}})
        original = self.path.read_bytes()
        with self.assertRaises(PairingError):
            trust.TrustStore(self.path)
        with self.assertRaises(PairingError):
            trust._atomic_document(self.path, {"text": "z" * trust.MAX_STATE_BYTES})
        with patch.object(trust.tempfile, "mkstemp", side_effect=OSError()), self.assertRaises(PairingError):
            trust._atomic_document(self.path, {})
        self.assertEqual(self.path.read_bytes(), original)
        # Simulate growth after the descriptor size check.
        def grown(descriptor, mode):
            trust.os.close(descriptor)
            return io.BytesIO(b"A" * 301)

        with patch.object(trust.os, "fdopen", side_effect=grown), self.assertRaises(PairingError):
            trust._read_document(self.path, 300)

    def test_bad_saved_identity_does_not_touch_the_device_store(self):
        for document in ({}, {"key_reference": "bad", "certificate": "", "encrypted_key": ""},
                         {"key_reference": "server-key/" + self.identifier, "certificate": "", "encrypted_key": "bad"}):
            trust._atomic_document(self.path, {"schema_version": 1, **document})
            with self.assertRaises(PairingError):
                trust.server_identity(self.path, self.credentials)
        self.credentials.set.assert_not_called()

    def test_store_refuses_empty_or_unretained_values_and_handles_absent_entries(self):
        store = trust.KeyringPairingSecrets()
        with patch.object(store, "_backend", return_value=self.credentials):
            with self.assertRaisesRegex(PairingError, "empty"):
                store.set("ref", "")
            self.credentials.get_password.return_value = None
            with self.assertRaisesRegex(PairingError, "rejected"):
                store.set("ref", self.token)
            store.delete("ref")
            self.credentials.delete_password.assert_not_called()

    def test_supported_chain_uses_the_selected_protected_backend(self):
        backend_class = type("Keyring", (), {"__module__": "keyring.backends.macOS"})
        first, second = backend_class(), backend_class()
        chained = type("ChainerBackend", (), {})
        chain = chained()
        chain.backends = [first, second]
        keyring = Mock()
        keyring.get_keyring.return_value = chain
        modules = {"keyring.backends.chainer": SimpleNamespace(ChainerBackend=chained),
                   "keyring.backends.macOS": SimpleNamespace(Keyring=backend_class)}
        store = trust.KeyringPairingSecrets()
        with (patch.dict(sys.modules, modules), patch.object(trust, "sys", SimpleNamespace(platform="darwin")),
              patch.object(trust.CredentialStore, "_keyring", return_value=(keyring, None))):
            self.assertIs(store._backend(), first)
            self.assertIs(store._backend(), first)
            keyring.get_keyring.assert_called_once()


class PairedAdapterTransport(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "device.json"
        self.server = transport.PairedServer(Mock(), self.path, credentials=Mock())
        self.client = transport.PairedClient(self.path, credentials=Mock())
        self.endpoint = Mock(address="127.0.0.1", port=1234, fingerprint=hashlib.sha256(b"fixture").hexdigest())
        self.endpoint.to_dict.return_value = {"local": True}

    def test_invalid_endpoint_and_unsupported_operations_fail_before_connect(self):
        with self.assertRaises(PairingError):
            transport.PinnedEndpoint.from_dict({"port": 1})
        for cert, fingerprint in (("test", "a" * 64), ("x" * 9000, "a" * 64)):
            with self.assertRaises(PairingError):
                transport.PinnedEndpoint("127.0.0.1", 1, cert, fingerprint)
        with patch.object(transport.socket, "create_connection") as connect:
            for method, path, device in (("GET", "/v1/status", "x"), ("PUT", "/v1/status", None)):
                with self.assertRaises(PairingError):
                    self.client._call(self.endpoint, method, path, device_id=device)
            connect.assert_not_called()
        with self.assertRaises(PairingError):
            self.server.start("127.0.0.1", port=-1)
        self.server._socket = Mock()
        with self.assertRaises(PairingError):
            self.server.start("127.0.0.1")

    def test_drain_listener_and_ignore_late_connections(self):
        self.server._accept()
        self.server._socket = Mock()
        connection = Mock()

        def late():
            self.server._stop.set()
            return connection, ("127.0.0.1", 2)

        self.server._socket.accept.side_effect = late
        self.server._accept()
        connection.close.assert_called_once()
        self.server._accept()
        self.server._workers.add(threading.current_thread())
        self.assertFalse(self.server.close())
        self.server._workers.clear()
        self.assertTrue(self.server.close())

    def test_missing_identity_stop_and_oversized_output_release_slots(self):
        for scenario in ("no identity", "stop", "oversized"):
            raw, active = Mock(), Mock()
            self.server._stop.clear()
            self.server._identity = Mock() if scenario != "no identity" else None
            if self.server._identity:
                self.server._identity.context.wrap_socket.return_value = active
            if scenario == "stop":
                self.server._stop.set()
            self.assertTrue(self.server._slots.acquire(blocking=False))
            with (patch.object(transport, "_receive", return_value=("GET", {}, b"")),
                  patch.object(self.server, "_route", return_value={"text": "A" * transport.MAX_BODY})):
                self.server._serve(raw)
            active.sendall.assert_not_called()
            self.assertFalse(self.server._clients)
        self.server._endpoint = self.endpoint
        with self.assertRaisesRegex(PairingError, "JSON"):
            self.server._route("POST /v1/pairing HTTP/1.1", {"host": "127.0.0.1:1234"}, b"{}")

    def test_client_refuses_wrong_endpoint_and_non_object_response(self):
        socket = MagicMock()
        secure = socket.__enter__.return_value
        self.endpoint.context.return_value.wrap_socket.return_value = socket
        with patch.object(transport.socket, "create_connection", return_value=MagicMock()):
            secure.getpeercert.return_value = b"different"
            with self.assertRaisesRegex(PairingError, "changed"):
                self.client._call(self.endpoint, "GET", "/v1/status")
            secure.sendall.assert_not_called()
            secure.getpeercert.return_value = b"fixture"
            with (patch.object(transport, "_receive", return_value=("HTTP/1.1 200 OK", {"content-type": "application/json"}, b"[]")),
                  self.assertRaisesRegex(PairingError, "Invalid companion response")):
                self.client._call(self.endpoint, "GET", "/v1/status")

    def test_rejected_or_expired_confirmation_remains_unpaired(self):
        expiry = time.time() + 90
        invitation = {"schema_version": 1, "endpoint": {}, "secret": "a" * 43, "expires_at": expiry}
        self.client._pending = (self.endpoint, "a" * 32, "x" * 43)
        with (patch.object(transport.PinnedEndpoint, "from_dict", return_value=self.endpoint),
              patch.object(self.client, "_call", return_value={}) as call,
              patch.object(transport, "token_digest", return_value="a" * 64)):
            for response in ({}, {"request_id": "a" * 32, "expires_at": expiry, "proof": "a" * 16}):
                call.return_value = response
                clock = Mock(time=Mock(return_value=expiry - 10),
                             monotonic=Mock(side_effect=[100, 111] if response else [1, 2]))
                with patch.object(transport, "time", clock), self.assertRaises(PairingError):
                    self.client.begin(invitation, label="Fixture", verified_fingerprint=self.endpoint.fingerprint)
                self.assertIsNone(self.client._pending)
        self.assertFalse(self.path.exists())

    def test_poll_checks_response_shape_and_disconnect_preserves_other_client(self):
        self.client._pending = (self.endpoint, "a" * 32, "x" * 43)
        self.client._pending_deadline = time.monotonic() + 60
        for data in ({"state": "unknown"}, {"state": "approved", "device_id": "a" * 32, "permissions": ["other"]}):
            with patch.object(self.client, "_call", return_value=data), self.assertRaises(PairingError):
                self.client.poll()
        self.client.credentials.set.assert_not_called()
        self.client._state = {"schema_version": 1, "credential_reference": "ref"}
        self.client.credentials.get.return_value = None
        with self.assertRaisesRegex(PairingError, "unavailable"):
            self.client.status()
        trust._atomic_document(self.path, {"schema_version": 1, "credential_reference": "other"})
        with self.assertRaisesRegex(PairingError, "changed"):
            self.client.disconnect()
        self.assertTrue(self.path.exists())
        self.client.credentials.delete.assert_not_called()
