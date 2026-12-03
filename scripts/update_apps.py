#!/usr/bin/env python3
"""
Auto-update all-apps.json to each upstream GitHub repo's latest release.

For every app whose downloadURL points at a GitHub Release asset:
  1. List the upstream repo's recent releases.
  2. Pick the newest suitable release (newest stable; prereleases only
     when the current entry already tracks a prerelease / rolling tag).
  3. Pick the .ipa asset that best matches the current asset's naming
     pattern (version numbers stripped before comparing).
  4. Rewrite version / date / size / downloadURL / release notes.

Apps that cannot be matched safely are skipped and reported, never
guessed. Rolling tags (e.g. "nightly") whose asset is replaced in place
are left alone: the existing URL already serves the newest build.

Uses GITHUB_TOKEN / GH_TOKEN when present (GitHub Actions provides one);
works unauthenticated for local runs, subject to API rate limits.
"""
import json
import os
import re
import sys
import urllib.error
import urllib.request
from difflib import SequenceMatcher
from urllib.parse import unquote

SOURCE_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "all-apps.json")
TOKEN = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")

# Entries pinned to a rolling tag: the download URL itself always
# resolves to the newest build, so do not "upgrade" them to an older
# dated stable release.
ROLLING_TAGS = {"nightly", "alpha", "beta", "latest", "continuous"}


def api(url):
    req = urllib.request.Request(url, headers={
        "User-Agent": "joy-gallery-updater",
        "Accept": "application/vnd.github+json",
        **({"Authorization": f"Bearer {TOKEN}"} if TOKEN else {}),
    })
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def strip_numbers(name, extra=()):
    s = name.lower()
    for e in extra:
        if e:
            s = s.replace(str(e).lower(), "#")
            s = s.replace(str(e).lower().lstrip("v"), "#")
    s = re.sub(r"\d+(?:\.\d+)+(?:\+\d+)?", "#", s)   # 1.2.3 / 1.2.3+45
    s = re.sub(r"\d{4}-\d{2}-\d{2}", "#", s)          # dates
    s = re.sub(r"\d+", "#", s)                        # remaining numbers
    return s


def pick_asset(old_asset, old_version, old_tag, assets):
    ipas = [a for a in assets if a["name"].lower().endswith(".ipa")]
    if not ipas:
        return None, "no .ipa asset in latest release"
    if len(ipas) == 1:
        return ipas[0], "only .ipa asset"
    old_norm = strip_numbers(old_asset, extra=(old_version, old_tag))
    scored = []
    for a in ipas:
        cand_norm = strip_numbers(a["name"])
        ratio = 1.0 if cand_norm == old_norm else SequenceMatcher(None, old_norm, cand_norm).ratio()
        scored.append((ratio, a))
    scored.sort(key=lambda x: x[0], reverse=True)
    best_ratio, best = scored[0]
    if best_ratio >= 0.98:
        return best, f"exact name pattern match ({best_ratio:.2f})"
    # Ambiguous multi-variant release: prefer the AltStore build, which is
    # the variant this source format targets.
    for ratio, a in scored:
        if "altstore" in a["name"].lower():
            return a, "multi-variant release, chose AltStore variant"
    if best_ratio >= 0.75 and best_ratio - scored[1][0] >= 0.1:
        return best, f"best name pattern match ({best_ratio:.2f})"
    return None, f"ambiguous .ipa assets: {[a['name'] for a in ipas]}"


def derive_version(tag, asset_name):
    m = re.search(r"\d+\.\d+(?:\.\d+)?(?:\+\d+)?", tag)
    if m:
        return m.group(0)
    m = re.search(r"\d+\.\d+(?:\.\d+)?(?:\+\d+)?", asset_name)
    if m:
        return m.group(0)
    return tag


def main():
    with open(SOURCE_FILE, encoding="utf-8") as f:
        data = json.load(f)

    updated, skipped, current = [], [], []

    for app in data.get("apps", []):
        name = app.get("name", "?")
        if not app.get("versions"):
            skipped.append((name, "no versions entry"))
            continue
        ver = app["versions"][0]
        url = ver.get("downloadURL", "")
        m = re.match(r"https://github\.com/([^/]+)/([^/]+)/releases/download/([^/]+)/(.+)", url)
        if not m:
            skipped.append((name, "downloadURL is not a GitHub Release asset"))
            continue
        owner, repo, tag_enc, asset_enc = m.groups()
        if f"{owner}/{repo}".lower() == "joy-y-y/joy-gallery":
            current.append((name, "self-hosted in Joy-y-y/joy-gallery (manually managed, e.g. funny-icon builds)"))
            continue
        old_tag = unquote(tag_enc)
        old_asset = unquote(asset_enc)

        if old_tag.lower() in ROLLING_TAGS:
            current.append((name, f"rolling tag '{old_tag}' already serves the newest build"))
            continue

        try:
            releases = api(f"https://api.github.com/repos/{owner}/{repo}/releases?per_page=10")
        except urllib.error.HTTPError as e:
            skipped.append((name, f"upstream repo {owner}/{repo} unreachable (HTTP {e.code})"))
            continue
        except Exception as e:  # network etc.
            skipped.append((name, f"upstream check failed: {e}"))
            continue

        releases = [r for r in releases if not r.get("draft")]
        if not releases:
            skipped.append((name, "upstream has no releases"))
            continue
        stable = [r for r in releases if not r.get("prerelease")]
        current_is_pre = any(r.get("tag_name") == old_tag and r.get("prerelease") for r in releases)
        candidates = stable if (stable and not current_is_pre) else releases
        rel = candidates[0]
        new_tag = rel.get("tag_name", "")

        if new_tag == old_tag:
            current.append((name, f"already latest ({old_tag})"))
            continue
        # Never downgrade to an older-dated release (protects rolling builds).
        if rel.get("published_at", "") < ver.get("date", ""):
            current.append((name, f"latest stable {new_tag} is older than current entry, kept"))
            continue

        asset, why = pick_asset(old_asset, ver.get("version", ""), old_tag, rel.get("assets", []))
        if asset is None:
            skipped.append((name, f"{new_tag}: {why}"))
            continue

        new_version = derive_version(new_tag, asset["name"])
        old_version = ver.get("version")
        ver["version"] = new_version
        # Preserve buildVersion only when the new tag/asset carries one.
        plus = re.search(r"\+(\d+)", new_tag) or re.search(r"\+(\d+)", asset["name"])
        if plus:
            ver["buildVersion"] = plus.group(1)
        elif "buildVersion" in ver:
            del ver["buildVersion"]
        ver["date"] = rel.get("published_at", ver.get("date"))
        ver["downloadURL"] = asset["browser_download_url"]
        ver["size"] = asset["size"]
        if rel.get("body"):
            ver["localizedDescription"] = rel["body"][:10000]
        updated.append((name, f"{old_version} ({old_tag}) -> {new_version} ({new_tag}), asset {asset['name']} [{why}]"))

    with open(SOURCE_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")

    print(f"UPDATED {len(updated)}")
    for n, d in updated:
        print(f"  + {n}: {d}")
    print(f"ALREADY CURRENT / KEPT {len(current)}")
    for n, d in current:
        print(f"  = {n}: {d}")
    print(f"SKIPPED {len(skipped)}")
    for n, d in skipped:
        print(f"  ! {n}: {d}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
