#!/usr/bin/env python3
"""Record a new app release in its F-Droid listing, before tools/publish.sh.

    tools/set_release.py APPID VERSION CODE TAG GITHUB_REPO

- Adds a Builds entry for CODE (fdroidserver attaches what's-new text only to
  versions with one) and raises CurrentVersion/CurrentVersionCode (a version
  above CurrentVersionCode is published as Beta).
- Writes metadata/APPID/en-US/changelogs/CODE.txt unless it already exists:
  fastlane/metadata/android/en-US/changelogs/CODE.txt at TAG in GITHUB_REPO,
  otherwise the summary line under "## VERSION" in its CHANGELOG.md.

Uses `gh api` for the GitHub reads. Safe to run twice.
"""
import base64
import json
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent


def update_listing(text: str, version: str, code: int, tag: str) -> str:
    """Return the listing with a Builds entry for `code` and the current version raised."""
    if not re.search(r"^Builds:\n", text, re.M):
        raise ValueError("listing has no Builds: section")
    if not re.search(rf"^    versionCode: {code}$", text, re.M):
        entry = (f"  - versionName: {version}\n    versionCode: {code}\n    commit: {tag}\n"
                 "    subdir: app\n    gradle:\n      - yes\n")
        # Append after the last line of the Builds list (indented lines after "Builds:").
        m = re.search(r"^Builds:\n(?:(?:  .*)?\n)*?(?=\S|\n\S|\Z)", text, re.M)
        block = m.group(0).rstrip("\n") + "\n"
        text = text[:m.start()] + block + entry + text[m.start() + len(block):]
    current = re.search(r"^CurrentVersionCode: (\d+)$", text, re.M)
    if current is None or int(current.group(1)) < code:
        text = re.sub(r"^CurrentVersion: .*\n", "", text, flags=re.M)
        text = re.sub(r"^CurrentVersionCode: .*\n", "", text, flags=re.M)
        text = text.rstrip("\n") + f"\nCurrentVersion: {version}\nCurrentVersionCode: {code}\n"
    return text


def notes_from_changelog(changelog: str, version: str):
    """The first paragraph under "## VERSION" (before any ### heading), or None."""
    m = re.search(rf"^## {re.escape(version)}(?![\w.-])[^\n]*\n(.*?)(?=^## |\Z)", changelog, re.M | re.S)
    if not m:
        return None
    for para in re.split(r"\n\s*\n", m.group(1).strip()):
        para = para.strip()
        if para and not para.startswith("#"):
            return " ".join(para.split())
    return None


def write_notes(path: pathlib.Path, notes: str) -> bool:
    """Write notes unless the file already exists (hand-written notes win)."""
    if path.exists():
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(notes.strip() + "\n")
    return True


def gh_file(repo: str, path: str, ref: str):
    r = subprocess.run(["gh", "api", f"repos/{repo}/contents/{path}?ref={ref}"],
                       capture_output=True, text=True)
    if r.returncode != 0:
        return None
    return base64.b64decode(json.loads(r.stdout)["content"]).decode()


def main(argv):
    if len(argv) != 6:
        sys.exit(__doc__)
    appid, version, code, tag, repo = argv[1:]
    for name, value, pattern in [("APPID", appid, r"[a-z][a-z0-9_]*(\.[a-z0-9_]+)+"),
                                 ("VERSION", version, r"[0-9][0-9A-Za-z.-]*"),
                                 ("CODE", code, r"[1-9][0-9]{0,9}"),
                                 ("TAG", tag, r"[0-9A-Za-z._-]+"),
                                 ("GITHUB_REPO", repo, r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")]:
        if not re.fullmatch(pattern, value):
            sys.exit(f"set_release: bad {name}: {value!r}")
    code = int(code)
    listing = ROOT / "metadata" / f"{appid}.yml"
    listing.write_text(update_listing(listing.read_text(), version, code, tag))
    print(f"set_release: {appid} {version} ({code}) in the listing")

    notes = gh_file(repo, f"fastlane/metadata/android/en-US/changelogs/{code}.txt", tag)
    if notes is None:
        changelog = gh_file(repo, "CHANGELOG.md", tag)
        notes = notes_from_changelog(changelog, version) if changelog else None
    target = ROOT / "metadata" / appid / "en-US" / "changelogs" / f"{code}.txt"
    if notes is None:
        print(f"set_release: no release notes found for {version}; add {target.relative_to(ROOT)} by hand")
    elif write_notes(target, notes):
        print(f"set_release: wrote {target.relative_to(ROOT)}")
    else:
        print(f"set_release: kept existing {target.relative_to(ROOT)}")


if __name__ == "__main__":
    main(sys.argv)
