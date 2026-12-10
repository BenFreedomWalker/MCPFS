from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from mcpfs.filesystem import (
    FilesystemError,
    list_directory,
    load_allowed_roots,
    read_file,
    resolve_workspace_path,
)


class FilesystemTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name).resolve()
        self.roots = (self.root,)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_load_roots_defaults_to_current_directory(self) -> None:
        roots = load_allowed_roots(str(self.root))
        self.assertEqual(roots, (self.root,))

    def test_resolve_relative_path_from_workspace_root(self) -> None:
        (self.root / "sample.txt").write_text("hello", encoding="utf-8")
        resolved = resolve_workspace_path("sample.txt", self.roots)
        self.assertEqual(resolved, self.root / "sample.txt")

    def test_reject_path_outside_workspace(self) -> None:
        outside = self.root.parent / "outside-mcpfs-test.txt"
        outside.write_text("private", encoding="utf-8")
        try:
            with self.assertRaises(FilesystemError):
                resolve_workspace_path(str(outside), self.roots)
        finally:
            outside.unlink(missing_ok=True)

    def test_read_file_returns_utf8_content(self) -> None:
        (self.root / "hello.txt").write_text("hello, MCPFS", encoding="utf-8")
        result = read_file("hello.txt", self.roots)
        self.assertEqual(result["content"], "hello, MCPFS")
        self.assertEqual(result["size"], len("hello, MCPFS".encode("utf-8")))

    def test_read_file_enforces_size_limit(self) -> None:
        (self.root / "large.txt").write_text("12345", encoding="utf-8")
        with self.assertRaises(FilesystemError):
            read_file("large.txt", self.roots, max_bytes=4)

    def test_read_file_rejects_non_utf8(self) -> None:
        (self.root / "binary.bin").write_bytes(b"\xff\xfe")
        with self.assertRaises(FilesystemError):
            read_file("binary.bin", self.roots)

    def test_list_directory_is_sorted_and_bounded(self) -> None:
        (self.root / "zeta.txt").write_text("z", encoding="utf-8")
        (self.root / "Alpha.txt").write_text("a", encoding="utf-8")
        (self.root / "middle.txt").write_text("m", encoding="utf-8")

        result = list_directory(".", self.roots, max_entries=2)
        names = [entry["name"] for entry in result["entries"]]
        self.assertEqual(names, ["Alpha.txt", "middle.txt"])
        self.assertTrue(result["truncated"])
        self.assertEqual(result["count"], 2)

    def test_list_directory_rejects_file(self) -> None:
        (self.root / "file.txt").write_text("x", encoding="utf-8")
        with self.assertRaises(FilesystemError):
            list_directory("file.txt", self.roots)

    def test_symlink_cannot_escape_workspace(self) -> None:
        outside_dir = Path(self.temp_dir.name).parent / (Path(self.temp_dir.name).name + "-outside")
        outside_dir.mkdir(exist_ok=True)
        outside_file = outside_dir / "secret.txt"
        outside_file.write_text("secret", encoding="utf-8")
        link = self.root / "escape"
        try:
            link.symlink_to(outside_file)
        except (OSError, NotImplementedError):
            self.skipTest("Symlink creation is not available on this platform")
        try:
            with self.assertRaises(FilesystemError):
                read_file("escape", self.roots)
        finally:
            link.unlink(missing_ok=True)
            outside_file.unlink(missing_ok=True)
            outside_dir.rmdir()


if __name__ == "__main__":
    unittest.main()
