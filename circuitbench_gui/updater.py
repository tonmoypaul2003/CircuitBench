"""Download and apply official CircuitBench Windows releases."""
from dataclasses import dataclass
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


REPOSITORY = "tonmoypaul2003/CircuitBench"
LATEST = f"https://api.github.com/repos/{REPOSITORY}/releases/latest"
ASSET_NAME = "CircuitBench.exe"
MAX_SIZE = 512 * 1024 * 1024


@dataclass(frozen=True)
class Release:
    tag: str
    url: str
    size: int
    sha256: str


def version_key(tag):
    match = re.fullmatch(r"v?(\d+)\.(\d+)(?:\.(\d+))?(?:\.(\d+))?(?:-(alpha|beta|rc)(?:[.-]?(\d+))?)?", tag)
    if match is None:
        raise ValueError("GitHub returned an unsupported version tag.")
    major, minor, patch, build, suffix, revision = match.groups()
    rank = {"alpha": 0, "beta": 1, "rc": 2, None: 3}[suffix]
    return int(major), int(minor), int(patch or 0), int(build or 0), rank, int(revision or 0)


class HttpsRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        url = urlsplit(newurl)
        if url.scheme != "https" or url.hostname not in {
            "api.github.com", "github.com", "release-assets.githubusercontent.com",
            "objects.githubusercontent.com", "github-releases.githubusercontent.com",
        }:
            raise ValueError("GitHub returned an unexpected download redirect.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def request(url, accept):
    headers = {"User-Agent": "CircuitBench-Updater", "Accept": accept}
    return build_opener(HttpsRedirect()).open(Request(url, headers=headers), timeout=20)


def newer_release(current):
    with request(LATEST, "application/vnd.github+json") as response:
        data = json.loads(response.read(2 * 1024 * 1024))
    tag = data.get("tag_name", "")
    if version_key(tag) <= version_key(current):
        return None
    url = f"https://github.com/{REPOSITORY}/releases/download/{tag}/{ASSET_NAME}"
    assets = [asset for asset in data.get("assets", []) if asset.get("name") == ASSET_NAME]
    if len(assets) != 1:
        raise ValueError("The latest release does not include one Windows executable.")
    asset = assets[0]
    digest = re.fullmatch(r"sha256:([a-fA-F0-9]{64})", asset.get("digest") or "")
    size = asset.get("size")
    if (asset.get("browser_download_url") != url or asset.get("state") != "uploaded"
            or type(size) is not int or not 1 <= size <= MAX_SIZE or digest is None):
        raise ValueError("GitHub did not provide verifiable executable metadata.")
    return Release(tag, url, size, digest[1].lower())


def download(release, executable, cancel, progress):
    """Stage a verified download next to the running executable for atomic replacement."""
    handle = tempfile.NamedTemporaryFile(
        dir=executable.parent, prefix=".circuitbench-update-", suffix=".download", delete=False
    )
    target = Path(handle.name)
    received = 0
    digest = hashlib.sha256()
    try:
        with handle, request(release.url, "application/octet-stream") as response:
            while not cancel.is_set():
                block = response.read(256 * 1024)
                if not block:
                    break
                received += len(block)
                if received > release.size:
                    raise ValueError("The download exceeded the expected file size.")
                digest.update(block)
                handle.write(block)
                progress(received)
        if cancel.is_set():
            target.unlink()
            return None
        if received != release.size or digest.hexdigest() != release.sha256:
            raise ValueError("The update failed the GitHub SHA-256 verification.")
        return target
    except Exception:
        target.unlink(missing_ok=True)
        raise


INSTALL_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$target = $env:CB_UPDATE_TARGET
$staged = $env:CB_UPDATE_STAGE
$backup = "$staged.backup"
$replaced = $false
try {
    $parent = Get-Process -Id ([int]$env:CB_UPDATE_PID) -ErrorAction SilentlyContinue
    if ($parent -and -not $parent.WaitForExit(60000)) {
        throw 'CircuitBench did not close before the update deadline.'
    }
    $stream = [IO.File]::OpenRead($staged)
    $sha256 = [Security.Cryptography.SHA256]::Create()
    try {
        $digest = [BitConverter]::ToString($sha256.ComputeHash($stream)).Replace('-', '')
    } finally {
        $sha256.Dispose()
        $stream.Dispose()
    }
    if ($digest -ne $env:CB_UPDATE_SHA256) {
        throw 'The staged executable no longer matches the GitHub checksum.'
    }
    for ($attempt = 0; ; $attempt++) {
        try {
            [IO.File]::Replace($staged, $target, $backup)
            $replaced = $true
            break
        } catch [IO.IOException] {
            if ($attempt -ge 39) { throw }
            Start-Sleep -Milliseconds 250
        }
    }
    $env:PYINSTALLER_RESET_ENVIRONMENT = '1'
    Start-Process -FilePath $target -WorkingDirectory ([IO.Path]::GetDirectoryName($target))
    try { [IO.File]::Delete($backup) } catch {}
} catch {
    $message = $_.Exception.Message
    if ($replaced -and [IO.File]::Exists($backup)) {
        try {
            [IO.File]::Replace($backup, $target, "$staged.failed")
            [IO.File]::Delete("$staged.failed")
            Start-Process -FilePath $target -WorkingDirectory ([IO.Path]::GetDirectoryName($target))
        } catch {
            $message += "`nRollback requires the backup at $backup."
        }
    }
    Add-Type -AssemblyName System.Windows.Forms
    [void][Windows.Forms.MessageBox]::Show($message, 'CircuitBench update')
    exit 1
} finally {
    try { [IO.File]::Delete($staged) } catch {}
}
exit 0
"""


def launch_installer(executable, staged, release):
    system_root = Path(os.environ["SystemRoot"])
    powershell = system_root / "System32/WindowsPowerShell/v1.0/powershell.exe"
    env = dict(os.environ, CB_UPDATE_TARGET=str(executable), CB_UPDATE_STAGE=str(staged),
               CB_UPDATE_PID=str(os.getpid()), CB_UPDATE_SHA256=release.sha256)
    encoded = base64.b64encode(INSTALL_SCRIPT.encode("utf-16-le")).decode("ascii")
    subprocess.Popen(
        [str(powershell), "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden",
         "-EncodedCommand", encoded],
        env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP,
    )
