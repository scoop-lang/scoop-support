"""Exercise real downloads, concurrent reuse and interrupted publication."""

import hashlib
import http.server
import io
import sys
import tarfile
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import download_support
import inputs


class DownloadTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="downloads with spaces-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve()
        self.requests = []
        self.body = b"fixed upstream input"
        self.interrupted = False
        owner = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                owner.requests.append(self.path)
                self.send_response(200)
                self.send_header(
                    "Content-Length", str(len(owner.body) + (10 if owner.interrupted else 0))
                )
                self.end_headers()
                self.wfile.write(owner.body)

            def log_message(self, *args):
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.url = f"http://127.0.0.1:{server.server_port}/input"

    def test_two_llvm_work_directories_share_the_original_archive(self):
        data = io.BytesIO()
        with tarfile.open(fileobj=data, mode="w:xz") as archive:
            entry = tarfile.TarInfo(f"llvm-project-{inputs.RELEASE['llvm']}.src/llvm/source.cpp")
            entry.size = len(self.body)
            archive.addfile(entry, io.BytesIO(self.body))
        self.body = data.getvalue()

        def from_server(destination, url, **kwargs):
            return download_support.obtain(destination, self.url, **kwargs)

        with (
            patch.dict(inputs.RELEASE, llvm_sha256=hashlib.sha256(self.body).hexdigest()),
            patch.object(inputs, "obtain", side_effect=from_server),
        ):
            first = inputs.prepare_llvm(self.root / "work one", self.root / "downloads")
            second = inputs.prepare_llvm(self.root / "work two", self.root / "downloads")
            again = inputs.prepare_llvm(self.root / "work one", self.root / "downloads")
        self.assertEqual(len(self.requests), 1)
        self.assertEqual(first, again)
        self.assertNotEqual(first, second)
        self.assertEqual(
            (first / "llvm/source.cpp").read_bytes(), (second / "llvm/source.cpp").read_bytes()
        )

    def test_mingw_work_directories_reuse_the_download_and_completed_extraction(self):
        version = inputs.RELEASE["llvm_mingw"]
        name = f"llvm-mingw-{version}-ucrt-x86_64"
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w") as archive:
            archive.writestr(f"{name}/bin/clang.exe", b"compiler input")
        self.body = data.getvalue()

        def from_server(destination, url):
            return download_support.obtain(destination, self.url)

        with patch.object(inputs, "obtain", side_effect=from_server):
            first = inputs.prepare_mingw(self.root / "downloads", self.root / "one", "ucrt")
            second = inputs.prepare_mingw(self.root / "downloads", self.root / "two", "ucrt")
            with patch.object(zipfile, "ZipFile", side_effect=AssertionError("archive reopened")):
                again = inputs.prepare_mingw(self.root / "downloads", self.root / "one", "ucrt")
        self.assertEqual(first, again)
        self.assertNotEqual(first, second)
        self.assertEqual((first / "bin/clang.exe").read_bytes(), b"compiler input")
        self.assertEqual((second / "bin/clang.exe").read_bytes(), b"compiler input")
        self.assertEqual(len(self.requests), 1)
        self.assertTrue((self.root / "downloads" / (name + ".zip")).is_file())


if __name__ == "__main__":
    unittest.main()
