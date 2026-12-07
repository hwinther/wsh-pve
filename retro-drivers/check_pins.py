#!/usr/bin/env python3
"""Compare built retro driver media with the pins the tests use, and with the `media` release.

    check_pins.py floppies <dir>             # build/retro-drivers (make retro-drivers)
    check_pins.py softgpu <dir>              # build/retro-drivers/softgpu (make retro-drivers-softgpu)
    check_pins.py --release floppies|softgpu <dir>

The first two forms fail (exit 1) unless the media in <dir> are exactly the pinned ones: every pinned
name is there with its size and sha256, and no other medium (*.img, *.iso) is, so a bump of
upstream.env that renames a medium fails until the pin moves with it. The pins:
  - floppies: RETRO_DRIVERS (and its MEDIA entries) in e2e/sparc/targets_dos.py;
  - softgpu: SOFTGPU_MEDIA in e2e/3dfx/win98/softgpu.py.

--release only reports (exit 0, also when assets are missing or differ; 2 when the release can't be
read): for every file in <dir>/SHA256SUMS (the media and their source tarballs) whether the `media`
release has an asset of that name and whether its sha256 is the built one. The sha256 is the asset's
digest from the GitHub API, or the downloaded asset's when the API has none (assets uploaded before
GitHub recorded digests). Nothing is uploaded. GITHUB_TOKEN or GH_TOKEN, when set, authenticates the
API request (the release is public). Markdown on stdout, ::warning:: lines for GitHub Actions.

retro-drivers.yml runs it after each build. Standard library only.
"""
import hashlib
import json
import os
import sys
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RELEASE_TAG = "media"


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def pins(kind):
    """name -> {"sha256", "size" (or None), "url"} of the pinned media of one pack."""
    if kind == "floppies":
        sys.path.insert(0, os.path.join(ROOT, "e2e", "sparc"))
        import targets_dos  # noqa: E402  (standard library only)
        out = {}
        for d in targets_dos.RETRO_DRIVERS.values():
            med = targets_dos.MEDIA[d["name"]]
            out[d["name"]] = {"sha256": d["sha256"], "size": med.get("size"), "url": med["url"]}
        return out
    if kind == "softgpu":
        sys.path.insert(0, os.path.join(ROOT, "e2e", "3dfx", "win98"))
        import softgpu  # noqa: E402  (standard library only)
        m = softgpu.SOFTGPU_MEDIA
        return {m["name"]: {"sha256": m["sha256"], "size": None, "url": m["url"]}}
    raise SystemExit(f"check_pins: unknown pack {kind!r} (floppies or softgpu)")


def check(kind, directory):
    pinned = pins(kind)
    built = sorted(f for f in os.listdir(directory) if f.lower().endswith((".img", ".iso")))
    bad = 0
    for name in built:
        if name not in pinned:
            print(f"::error::{name}: built, but not pinned (pinned: {', '.join(sorted(pinned))}); "
                  "move the pin with upstream.env")
            bad += 1
    for name, pin in sorted(pinned.items()):
        path = os.path.join(directory, name)
        if not os.path.isfile(path):
            print(f"::error::{name}: pinned, but not built")
            bad += 1
            continue
        size, digest = os.path.getsize(path), sha256(path)
        if pin["size"] is not None and size != pin["size"]:
            print(f"::error::{name}: {size} bytes, pinned {pin['size']}")
            bad += 1
        elif digest != pin["sha256"]:
            print(f"::error::{name}: sha256 {digest}, pinned {pin['sha256']}")
            bad += 1
        else:
            print(f"{name}: {size} bytes, sha256 {digest}: the pinned medium")
    return 1 if bad else 0


def api_get(url):
    req = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json",
                                               "User-Agent": "wsh-pve-check-pins"})
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def download_sha256(url):
    h = hashlib.sha256()
    req = urllib.request.Request(url, headers={"User-Agent": "wsh-pve-check-pins"})
    with urllib.request.urlopen(req, timeout=300) as r:
        for block in iter(lambda: r.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def release(kind, directory):
    pins(kind)  # an unknown pack fails here
    repo = os.environ.get("GITHUB_REPOSITORY", "hwinther/wsh-pve")
    try:
        rel = api_get(f"https://api.github.com/repos/{repo}/releases/tags/{RELEASE_TAG}")
    except (urllib.error.URLError, OSError, ValueError) as e:
        print(f"::warning::the {RELEASE_TAG} release of {repo} can't be read: {e}")
        return 2
    assets = {a["name"]: a for a in rel.get("assets", [])}
    with open(os.path.join(directory, "SHA256SUMS")) as f:
        sums = [line.split(None, 1) for line in f if line.strip()]
    print(f"| File | Built sha256 | `{RELEASE_TAG}` release |")
    print("| --- | --- | --- |")
    for digest, name in sums:
        name = name.strip().lstrip("*")
        asset = assets.get(name)
        if asset is None:
            state = "missing"
            print(f"::warning::{name}: not an asset of the {RELEASE_TAG} release", file=sys.stderr)
        else:
            have = (asset.get("digest") or "").removeprefix("sha256:")
            how = "digest"
            if not have:
                how = "downloaded"
                try:
                    have = download_sha256(asset["browser_download_url"])
                except (urllib.error.URLError, OSError) as e:
                    have, how = "", f"download failed: {e}"
            if have == digest:
                state = f"same ({how})"
            else:
                state = f"differs ({how}: {have or 'unknown'})"
                print(f"::warning::{name}: the {RELEASE_TAG} release's asset has sha256 {have or 'unknown'}, "
                      f"built {digest}", file=sys.stderr)
        print(f"| `{name}` | `{digest}` | {state} |")
    return 0


def main(argv):
    if len(argv) == 3 and argv[0] == "--release":
        return release(argv[1], argv[2])
    if len(argv) == 2 and not argv[0].startswith("-"):
        return check(argv[0], argv[1])
    print(__doc__.strip(), file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
