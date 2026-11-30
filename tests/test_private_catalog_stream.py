import http.client
import io
import unittest
from types import SimpleNamespace
from urllib.parse import urlsplit

from mariana.private_catalog import CatalogError, CatalogUnavailable
from mariana.private_catalog_stream import CatalogStream


class CatalogStub:
    payload = bytes(range(256)) * 1024

    def __init__(self):
        self.active = True
        self.opens = 0

    def describe(self, recording_id, edition_id):
        if not self.active:
            raise CatalogUnavailable("Edition unavailable")
        return SimpleNamespace(byte_length=len(self.payload))

    def open_audio(self, recording_id, edition_id):
        info = self.describe(recording_id, edition_id)
        self.opens += 1
        return info, io.BytesIO(self.payload)


class PrivateCatalogStreamTests(unittest.TestCase):
    def setUp(self):
        self.store = CatalogStub()
        self.stream = CatalogStream(self.store)
        self.addCleanup(self.stream.close)
        self.url = urlsplit(self.stream.url_for("duet", "radio"))

    def request(self, method="GET", path=None, **headers):
        conn = http.client.HTTPConnection(self.url.hostname, self.url.port, timeout=3)
        try:
            conn.request(method, path or self.url.path, headers=headers)
            response = conn.getresponse()
            return response.status, dict(response.getheaders()), response.read()
        finally:
            conn.close()

    def test_full_and_range_reads_reopen_grant(self):
        size = len(self.store.payload)
        for byte_range, expected in [
            ("bytes=65535-65537", (65535, 65537)),
            ("bytes=262140-", (size - 4, size - 1)),
            ("bytes=-5", (size - 5, size - 1)),
            ("bytes=262140-999999", (size - 4, size - 1)),
        ]:
            with self.subTest(byte_range=byte_range):
                start, end = expected
                code, headers, data = self.request(Range=byte_range)
                self.assertEqual(code, 206)
                self.assertEqual(headers["Content-Range"], f"bytes {start}-{end}/{size}")
                self.assertEqual(headers["Content-Length"], str(end - start + 1))
                self.assertEqual(data, self.store.payload[start:end + 1])
        self.assertEqual(self.request()[2], self.store.payload)
        code, headers, data = self.request("HEAD")
        self.assertEqual((code, headers["Accept-Ranges"], headers["Content-Length"], data), (200, "bytes", str(size), b""))
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertEqual(self.store.opens, 6)

    def test_invalid_and_unsatisfiable_range_have_no_audio(self):
        for value in ("bytes=-", "bytes=4-2", "bytes=300000-", "bytes=1-2,4-5", "bytes=-0"):
            with self.subTest(value=value):
                code, headers, data = self.request(Range=value)
                self.assertEqual((code, data), (416, b""))
                self.assertEqual(headers["Content-Range"], f"bytes */{len(self.store.payload)}")

    def test_grant_withdrawal_applies_to_an_already_issued_url(self):
        self.assertEqual(self.request(Range="bytes=0-0")[0], 206)
        self.store.active = False
        self.assertEqual(self.request()[0], 404)
        self.assertEqual(self.request("HEAD")[0], 404)
        self.assertEqual(self.request(Range="bytes=1-")[0], 404)
        with self.assertRaises(CatalogUnavailable):
            self.stream.url_for("duet", "radio")

    def test_only_issued_native_urls_can_open_audio(self):
        self.assertEqual(self.url.hostname, "127.0.0.1")
        self.assertNotIn("duet", self.url.path)
        self.assertEqual(self.stream.url_for("duet", "radio"), self.url.geturl())
        self.assertNotEqual(self.stream.url_for("duet", "album"), self.url.geturl())
        self.assertEqual(self.request(path="/")[0], 404)
        self.assertEqual(self.request(Host="example.invalid")[0], 404)
        self.assertEqual(self.request(Origin="https://example.invalid")[0], 404)
        self.assertEqual(self.store.opens, 0)

    def test_close_releases_listener_and_rejects_new_urls(self):
        self.stream.close()
        with self.assertRaises(OSError):
            self.request()
        with self.assertRaises(CatalogError):
            self.stream.url_for("duet", "radio")
