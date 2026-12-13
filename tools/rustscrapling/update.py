"""Vendor pinned RustScrapling release binaries into this repository.

Usage::

    python tools/rustscrapling/update.py [vX.Y.Z]   # default: v0.2.0

Downloads the four upstream release assets for one version from
https://github.com/iiinno/RustScrapling/releases, verifies every asset
against the release ``SHA256SUMS`` file, extracts only the binary plus
the licence/NOTICE/SBOM files into a staged tree, sanity-checks each
binary's magic bytes, and only then replaces ``bin/``, ``licenses/``,
the licence files and ``manifest.json`` in this directory (deleting
stale entries). A failed download or hash therefore leaves the
existing vendored tree untouched. Standard library only.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import sys
import tarfile
import tempfile
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
RELEASE_BASE = "https://github.com/iiinno/RustScrapling/releases/download"
DOWNLOAD_TIMEOUT_SECONDS = 180

#: platform key -> (asset template, binary name inside the archive)
PLATFORMS = {
    "linux-x86_64": (
        "rustscrapling-{v}-x86_64-unknown-linux-gnu.tar.gz",
        "rustscrapling",
    ),
    "linux-aarch64": (
        "rustscrapling-{v}-aarch64-unknown-linux-gnu.tar.gz",
        "rustscrapling",
    ),
    "darwin-aarch64": (
        "rustscrapling-{v}-aarch64-apple-darwin.tar.gz",
        "rustscrapling",
    ),
    "windows-x86_64": (
        "rustscrapling-{v}-x86_64-pc-windows-msvc.zip",
        "rustscrapling.exe",
    ),
}
LICENSE_FILES = ("LICENSE", "NOTICE", "THIRD_PARTY_LICENSES.md", "SBOM.cdx.json")


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _download(url: str, dest: Path) -> None:
    with urllib.request.urlopen(url, timeout=DOWNLOAD_TIMEOUT_SECONDS) as response:
        with dest.open("wb") as out:
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                out.write(chunk)


def _safe_member(name: str) -> bool:
    parts = Path(name).parts
    return not name.startswith(("/", "\\")) and ".." not in parts


def _archive_members(path: Path):
    """Yield (member_name, bytes) for regular files in a tar.gz or zip."""
    if path.suffix == ".zip":
        with zipfile.ZipFile(path) as archive:
            for info in archive.infolist():
                if info.is_dir():
                    continue
                yield info.filename, archive.read(info.filename)
    else:
        with tarfile.open(path, "r:gz") as archive:
            for member in archive.getmembers():
                if not member.isfile():
                    continue
                handle = archive.extractfile(member)
                yield member.name, handle.read() if handle else b""


def _check_magic(platform: str, data: bytes) -> None:
    head = data[:4]
    if platform.startswith("linux"):
        ok = head.startswith(b"\x7fELF")
    elif platform.startswith("windows"):
        ok = head[:2] == b"MZ"
    else:  # darwin Mach-O (64-bit, either byte order, or fat)
        ok = head in (b"\xcf\xfa\xed\xfe", b"\xfe\xed\xfa\xcf", b"\xca\xfe\xba\xbe")
    if not ok:
        raise SystemExit(f"unexpected binary magic for {platform}: {head!r}")


def main(argv: list[str]) -> int:
    tag = argv[1] if len(argv) > 1 else "v0.2.0"
    if not tag.startswith("v"):
        tag = f"v{tag}"
    version = tag[1:]
    base_url = f"{RELEASE_BASE}/{tag}"
    with tempfile.TemporaryDirectory(prefix="rustscrapling-vendor-") as tmp:
        work = Path(tmp)
        staged = work / "staged"
        (staged / "bin").mkdir(parents=True)
        sums_path = work / "SHA256SUMS"
        _download(f"{base_url}/SHA256SUMS", sums_path)
        expected = {}
        for line in sums_path.read_text(encoding="utf-8").splitlines():
            parts = line.split()
            if len(parts) == 2:
                expected[parts[1].lstrip("*")] = parts[0]
        manifest_platforms = {}
        license_files: dict[str, bytes] = {}
        license_dir_files: dict[str, bytes] = {}
        for key, (template, binary_name) in PLATFORMS.items():
            asset = template.format(v=tag)
            archive_path = work / asset
            _download(f"{base_url}/{asset}", archive_path)
            digest = _sha256_file(archive_path)
            if expected.get(asset) != digest:
                raise SystemExit(f"SHA-256 mismatch for {asset}: {digest}")
            binary_data = None
            for member_name, data in _archive_members(archive_path):
                if not _safe_member(member_name):
                    raise SystemExit(f"unsafe archive member: {member_name}")
                parts = Path(member_name).parts
                if Path(member_name).name == binary_name and len(parts) == 2:
                    binary_data = data
                # Licence files are identical across platform assets;
                # collect them from the first (linux-x86_64) archive.
                if key == "linux-x86_64":
                    if parts[-1] in LICENSE_FILES and len(parts) == 2:
                        license_files[parts[-1]] = data
                    elif len(parts) == 3 and parts[1] == "licenses":
                        license_dir_files[parts[-1]] = data
            if binary_data is None:
                raise SystemExit(f"binary {binary_name} not found in {asset}")
            _check_magic(key, binary_data)
            dest = staged / "bin" / key / binary_name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(binary_data)
            if not key.startswith("windows"):
                dest.chmod(0o755)
            manifest_platforms[key] = {
                "asset": asset,
                "asset_sha256": digest,
                "binary": f"bin/{key}/{binary_name}",
                "binary_sha256": hashlib.sha256(binary_data).hexdigest(),
                "binary_size": len(binary_data),
            }
            print(f"staged {key}: {asset} ({len(binary_data)} bytes)")
        missing = [name for name in LICENSE_FILES if name not in license_files]
        if missing:
            raise SystemExit(f"missing required licence files in archive: {missing}")
        if not license_dir_files:
            raise SystemExit("no licenses/ files found in archive")
        for name, data in license_files.items():
            (staged / name).write_bytes(data)
        for name, data in license_dir_files.items():
            target = staged / "licenses" / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        manifest = {
            "name": "rustscrapling",
            "version": version,
            "tag": tag,
            "license": "BSD-3-Clause",
            "release_url": f"https://github.com/iiinno/RustScrapling/releases/tag/{tag}",
            "platforms": manifest_platforms,
            "license_files": {
                name: hashlib.sha256(data).hexdigest()
                for name, data in sorted(license_files.items())
            },
            "licenses_dir_files": {
                f"licenses/{name}": hashlib.sha256(data).hexdigest()
                for name, data in sorted(license_dir_files.items())
            },
        }
        (staged / "manifest.json").write_text(
            json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        # Final step only, after every download/hash/extract verified:
        # replace the vendored tree wholesale (pruning stale entries),
        # manifest last.
        if (HERE / "bin").exists():
            shutil.rmtree(HERE / "bin")
        shutil.move(str(staged / "bin"), str(HERE / "bin"))
        if (HERE / "licenses").exists():
            shutil.rmtree(HERE / "licenses")
        shutil.move(str(staged / "licenses"), str(HERE / "licenses"))
        for name in LICENSE_FILES:
            shutil.move(str(staged / name), str(HERE / name))
        shutil.move(str(staged / "manifest.json"), str(HERE / "manifest.json"))
    print(f"wrote {HERE / 'manifest.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
