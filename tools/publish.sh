#!/usr/bin/env bash
# Refresh the Cybercore F-Droid repository from the apps' GitHub releases.
#
#   tools/publish.sh           # add any new releases, re-sign the index
#
# For every app in apps.tsv, this downloads the latest release APK and its
# .sha256, checks the checksum and the developer signing certificate pinned in
# apps.tsv, and adds the APK as repo/<appid>_<versionCode>.apk if it's new.
# Then `fdroid update` rebuilds and signs the index with the repo key, which
# lives only on Blackbox (~/Vaults/android/fdroid-index.{p12,env}).
# Review `git status`, then commit and open a PR; Pages serves `main`.
set -euo pipefail

FDROID="${FDROID:-$HOME/.local/share/fdroidserver-venv/bin/fdroid}"
KEY_ENV="${FDROID_KEY_ENV:-$HOME/Vaults/android/fdroid-index.env}"
export ANDROID_HOME="${ANDROID_HOME:-$HOME/android}"
APKSIGNER="$ANDROID_HOME/build-tools/36.0.0/apksigner"
AAPT2="$ANDROID_HOME/build-tools/36.0.0/aapt2"

die() { printf '✖ %s\n' "$*" >&2; exit 1; }
say() { printf '▸ %s\n' "$*"; }

cd "$(dirname "$0")/.."
if [[ "$FDROID" != */* ]]; then
  FDROID="$(command -v "$FDROID" || true)"
fi
[[ -x "$FDROID" ]] || die "fdroidserver not found at ${FDROID:-${FDROID:-fdroid}} (python3 -m venv … && pip install fdroidserver)"
[[ -r "$KEY_ENV" ]] || die "repo signing env not found: $KEY_ENV"

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
added=0
while IFS=$'\t' read -r repo asset appid cert; do
  [[ -z "$repo" || "$repo" == \#* ]] && continue
  tag=$(gh release list -R "cybercoretech/$repo" --limit 100 --json tagName,publishedAt \
    --jq 'sort_by(.publishedAt) | last.tagName') || die "no release for $repo"
  [[ -n "$tag" ]] || die "no release for $repo"
  # Checksum comes from <asset>.sha256, or from SHA256SUMS when a release
  # publishes one combined file instead.
  # (gh succeeds if any pattern matches, so check which files actually arrived.)
  gh release download "$tag" -R "cybercoretech/$repo" -p "$asset" -p "$asset.sha256" -p SHA256SUMS -D "$tmp/$repo" --clobber
  if [[ -f "$tmp/$repo/$asset.sha256" ]]; then
    expected=$(awk 'NR == 1 { print $1 }' "$tmp/$repo/$asset.sha256")
  elif [[ -f "$tmp/$repo/SHA256SUMS" ]]; then
    expected=$(awk -v f="$asset" '$2 == f || $2 == "*" f { print $1; exit }' "$tmp/$repo/SHA256SUMS")
  else
    die "$repo $tag: no $asset.sha256 or SHA256SUMS in the release"
  fi
  actual=$(sha256sum "$tmp/$repo/$asset" | awk '{ print $1 }')
  [[ "$expected" =~ ^[[:xdigit:]]{64}$ && "$actual" == "$expected" ]] || die "$repo $tag: SHA-256 mismatch"
  signers=$("$APKSIGNER" verify --print-certs "$tmp/$repo/$asset")
  got=$(sed -n 's/.*certificate SHA-256 digest: //p' <<<"$signers"); got=${got%%$'\n'*}
  [[ "$got" == "$cert" ]] || die "$repo $tag: signed by $got, expected $cert"
  badging=$("$AAPT2" dump badging "$tmp/$repo/$asset"); badging=${badging%%$'\n'*}
  [[ "$badging" == *"name='$appid'"* ]] || die "$repo $tag: package isn't $appid"
  code=$(sed -E "s/.*versionCode='([0-9]+)'.*/\1/" <<<"$badging")
  if [[ -f "repo/${appid}_$code.apk" ]]; then
    say "$appid $tag ($code): already listed"
  else
    cp "$tmp/$repo/$asset" "repo/${appid}_$code.apk"; added=$((added + 1))
    say "$appid $tag ($code): verified and added"
  fi
done < apps.tsv

say "Rebuilding and signing the index…"
set -a
# shellcheck source=/dev/null
. "$KEY_ENV"
set +a
# Every file the signed index points at (APKs, icons, screenshots) must exist.
# fdroidserver has been seen dropping other apps' hashed icon files on the run
# that adds a new app; a second run restores them. Never commit a broken repo.
missing_refs() {
  python3 -I - <<'PY'
import json, os
d = json.load(open("repo/index-v2.json"))
miss = []
for p in d["packages"].values():
    m = p["metadata"]
    refs = [x["name"] for x in m.get("icon", {}).values()]
    for kind in (m.get("screenshots") or {}).values():
        for lst in kind.values():
            refs += [x["name"] for x in lst]
    refs += [v["file"]["name"] for v in p["versions"].values()]
    miss += [r for r in refs if not os.path.exists("repo" + r)]
print("\n".join(miss))
PY
}
for attempt in 1 2; do
  if ! update_output=$("$FDROID" update --use-date-from-apk 2>&1); then
    printf '%s\n' "$update_output" | grep -v 'unsafe permissions' >&2 || true
    die "fdroid update failed; the repository index was not verified"
  fi
  printf '%s\n' "$update_output" | grep -v 'unsafe permissions' | grep -E 'ERROR|WARNING|Finished' || true
  missing=$(missing_refs)
  [[ -z "$missing" ]] && break
  say "index references missing files (attempt $attempt):"; printf '%s\n' "$missing" | sed 's/^/  /'
done
[[ -z "$missing" ]] || die "the index still references missing files; not safe to commit"
say "Index verified: every referenced APK, icon and screenshot exists."
say "$added new APK(s). Review 'git status', then commit and open a PR."
