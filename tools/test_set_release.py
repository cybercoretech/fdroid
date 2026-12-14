"""Tests for tools/set_release.py. Run: python3 -I tools/test_set_release.py"""
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import set_release  # noqa: E402

LISTING = """Name: Rewind

Builds:
  - versionName: 0.2.0
    versionCode: 5
    commit: 0.2.0
    subdir: app
    gradle:
      - yes

AutoUpdateMode: Version
UpdateCheckMode: Tags
CurrentVersion: 0.2.0
CurrentVersionCode: 5
"""

CHANGELOG = """# Changelog

## Unreleased

### Something
- not released

## 0.2.1 — 2026-12-13

An About screen in the page menu, and List page icons that stay readable on any theme.

### About
- details

## 0.2.0 — 2026-12-12

Widgets and themes.
"""


class UpdateListing(unittest.TestCase):
    def test_adds_build_and_sets_current_version(self):
        out = set_release.update_listing(LISTING, "0.2.1", 6, "0.2.1")
        self.assertIn("  - versionName: 0.2.1\n    versionCode: 6\n    commit: 0.2.1\n", out)
        self.assertTrue(out.endswith("CurrentVersion: 0.2.1\nCurrentVersionCode: 6\n"))
        self.assertLess(out.index("versionCode: 5"), out.index("versionCode: 6"))

    def test_is_idempotent(self):
        once = set_release.update_listing(LISTING, "0.2.1", 6, "0.2.1")
        self.assertEqual(once, set_release.update_listing(once, "0.2.1", 6, "0.2.1"))

    def test_never_lowers_the_current_version(self):
        out = set_release.update_listing(LISTING, "0.1.9", 4, "0.1.9")
        self.assertIn("CurrentVersionCode: 5\n", out)

    def test_refuses_a_listing_without_builds(self):
        with self.assertRaises(ValueError):
            set_release.update_listing("Name: X\n", "1.0.0", 1, "1.0.0")


class NotesFromChangelog(unittest.TestCase):
    def test_takes_the_versions_summary_line(self):
        self.assertEqual(
            set_release.notes_from_changelog(CHANGELOG, "0.2.1"),
            "An About screen in the page menu, and List page icons that stay readable on any theme.",
        )

    def test_does_not_match_a_longer_version(self):
        self.assertIsNone(set_release.notes_from_changelog("## 0.2.10 — x\n\nTen.\n", "0.2.1"))

    def test_missing_version_gives_none(self):
        self.assertIsNone(set_release.notes_from_changelog(CHANGELOG, "9.9.9"))


class WriteNotes(unittest.TestCase):
    def test_keeps_an_existing_notes_file(self):
        with tempfile.TemporaryDirectory() as d:
            f = pathlib.Path(d) / "6.txt"
            f.write_text("hand written\n")
            self.assertFalse(set_release.write_notes(f, "auto"))
            self.assertEqual(f.read_text(), "hand written\n")

    def test_writes_new_notes(self):
        with tempfile.TemporaryDirectory() as d:
            f = pathlib.Path(d) / "x" / "6.txt"
            self.assertTrue(set_release.write_notes(f, "auto"))
            self.assertEqual(f.read_text(), "auto\n")


if __name__ == "__main__":
    unittest.main()
