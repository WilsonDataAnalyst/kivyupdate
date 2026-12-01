"""GitHub-powered updates for the app_code folder.

How it works
  1. In the background the app asks GitHub for the latest Release of your repo.
  2. If it is newer than app_code/version.txt, the release's app_code.zip is
     downloaded, checked, and unpacked into update/staging.
  3. The NEXT time the app starts, launcher.py swaps the staged folder in.
  4. If the new version crashes on that first run, the old version is restored
     and the broken release is never installed again.
"""
import hashlib
import json
import os
import re
import shutil
import sys
import threading
import urllib.request
import zipfile
from urllib.parse import urlparse

API = "https://api.github.com"
ASSET_NAME = "app_code.zip"
MAX_DOWNLOAD = 100 * 1024 * 1024  # refuse anything larger than 100 MB


def base_dir():
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def paths(base=None):
    b = base or base_dir()
    upd = os.path.join(b, "update")
    return {"code": os.path.join(b, "app_code"), "old": os.path.join(b, "app_code.old"),
            "upd": upd, "staging": os.path.join(upd, "staging"),
            "ready": os.path.join(upd, "ready.json"), "bad": os.path.join(upd, "bad_version.txt"),
            "part": os.path.join(upd, "app_code.zip.part")}


def parse_version(text):
    """'v1.2.10' -> (1, 2, 10). None if it does not look like a version."""
    m = re.match(r"^v?(\d+(?:\.\d+)*)", str(text).strip())
    return tuple(int(x) for x in m.group(1).split(".")) if m else None


def current_version(base=None):
    try:
        with open(os.path.join(paths(base)["code"], "version.txt"), encoding="utf-8") as f:
            return f.read().strip() or "0.0.0"
    except OSError:
        return "0.0.0"


def staged_version(base=None):
    """Version that is downloaded and waiting for the next restart (or None)."""
    try:
        with open(paths(base)["ready"], encoding="utf-8") as f:
            return json.load(f)["version"]
    except (OSError, ValueError, KeyError):
        return None


def _bad_version(base):
    try:
        with open(paths(base)["bad"], encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return None


def _mark_bad(base, version):
    p = paths(base)
    os.makedirs(p["upd"], exist_ok=True)
    with open(p["bad"], "w", encoding="utf-8") as f:
        f.write(version)


def _open(url, timeout=8):
    u = urlparse(url)
    local = u.hostname in ("127.0.0.1", "localhost")
    if u.scheme != "https" and not local:
        raise ValueError("refusing non-HTTPS update URL: " + url)
    req = urllib.request.Request(url, headers={"User-Agent": "app-updater",
                                               "Accept": "application/vnd.github+json"})
    return urllib.request.urlopen(req, timeout=timeout)


def check_latest(repo, base=None, api=API):
    """Return {'version','url','digest'} if GitHub has a newer, not-known-bad release, else None."""
    with _open("%s/repos/%s/releases/latest" % (api, repo)) as r:
        data = json.loads(r.read().decode("utf-8"))
    version = str(data.get("tag_name", "")).lstrip("vV")
    newest, have = parse_version(version), parse_version(current_version(base))
    if newest is None or have is None or newest <= have:
        return None
    if version == _bad_version(base):
        return None
    for a in data.get("assets", []):
        if a.get("name") == ASSET_NAME:
            return {"version": version, "url": a["browser_download_url"], "digest": a.get("digest")}
    return None


def _safe_extract(zf, dest):
    root = os.path.realpath(dest)
    if sum(m.file_size for m in zf.infolist()) > 3 * MAX_DOWNLOAD:
        raise ValueError("zip is unreasonably large")
    for m in zf.infolist():
        target = os.path.realpath(os.path.join(dest, m.filename))
        if target != root and not target.startswith(root + os.sep):
            raise ValueError("unsafe path in zip: " + m.filename)
    zf.extractall(dest)


def download_and_stage(info, base=None):
    p = paths(base)
    os.makedirs(p["upd"], exist_ok=True)
    try:
        size = 0
        with _open(info["url"], timeout=30) as r, open(p["part"], "wb") as f:
            while True:
                chunk = r.read(65536)
                if not chunk:
                    break
                size += len(chunk)
                if size > MAX_DOWNLOAD:
                    raise ValueError("download too large")
                f.write(chunk)
        digest = info.get("digest")
        if digest and digest.startswith("sha256:"):
            h = hashlib.sha256()
            with open(p["part"], "rb") as f:
                for block in iter(lambda: f.read(65536), b""):
                    h.update(block)
            if h.hexdigest() != digest.split(":", 1)[1]:
                raise ValueError("download is corrupt (checksum mismatch)")
        with zipfile.ZipFile(p["part"]) as zf:
            if zf.testzip() is not None:
                raise ValueError("zip is corrupt")
            names = zf.namelist()
            if "main.py" not in names or "version.txt" not in names:
                raise ValueError("zip must contain main.py and version.txt at its top level")
            if zf.read("version.txt").decode("utf-8").strip() != info["version"]:
                raise ValueError("version.txt inside the zip does not match the release tag")
            shutil.rmtree(p["staging"], ignore_errors=True)
            _safe_extract(zf, os.path.join(p["staging"], "app_code"))
        with open(p["ready"], "w", encoding="utf-8") as f:
            json.dump({"version": info["version"]}, f)
    except Exception:
        shutil.rmtree(p["staging"], ignore_errors=True)
        raise
    finally:
        try:
            os.remove(p["part"])
        except OSError:
            pass


def check_and_stage(repo, base=None, api=API, log=lambda m: None):
    """Whole background job. Never raises: being offline must not bother the user."""
    try:
        info = check_latest(repo, base, api)
        if not info:
            log("up to date (%s)" % current_version(base))
            return None
        have = staged_version(base)
        if have and parse_version(have) >= parse_version(info["version"]):
            return have
        log("downloading update %s" % info["version"])
        download_and_stage(info, base)
        log("update %s ready for next start" % info["version"])
        return info["version"]
    except Exception as e:
        log("update check failed: %s" % e)
        return None


def start_background_check(repo, base=None, api=API, log=lambda m: None):
    t = threading.Thread(target=check_and_stage, args=(repo, base, api, log), daemon=True)
    t.start()
    return t


def apply_staged(base=None):
    """Called at startup, BEFORE the app code is loaded. Returns the applied version or None."""
    p = paths(base)
    staged = os.path.join(p["staging"], "app_code")
    version = staged_version(base)
    if not version or not os.path.isdir(staged):
        return None
    try:
        shutil.rmtree(p["old"], ignore_errors=True)
        if os.path.isdir(p["code"]):
            os.replace(p["code"], p["old"])
        os.replace(staged, p["code"])
    except OSError:
        # e.g. a file is locked: put everything back and try again next start
        if not os.path.isdir(p["code"]) and os.path.isdir(p["old"]):
            os.replace(p["old"], p["code"])
        return None
    for leftover in (p["ready"],):
        try:
            os.remove(leftover)
        except OSError:
            pass
    shutil.rmtree(p["staging"], ignore_errors=True)
    return version


def rollback(base=None):
    p = paths(base)
    if not os.path.isdir(p["old"]):
        return False
    shutil.rmtree(p["code"], ignore_errors=True)
    os.replace(p["old"], p["code"])
    return True


def run_with_rollback(base, applied_version, run, log=lambda m: None):
    """Run the app. If a freshly installed update crashes, restore the previous version."""
    try:
        run()
    except SystemExit:
        raise
    except Exception as e:
        if not (applied_version and rollback(base)):
            raise
        log("version %s crashed (%r) - rolled back to %s" % (applied_version, e, current_version(base)))
        _mark_bad(base, applied_version)
        code = paths(base)["code"]
        for name, mod in list(sys.modules.items()):  # forget modules loaded from the bad version
            f = getattr(mod, "__file__", None) or ""
            if f.startswith(code):
                del sys.modules[name]
        run()
