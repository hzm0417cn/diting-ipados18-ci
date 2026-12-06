#!/usr/bin/env python3
"""Force Mach-O objects to the iOS platform.

This host builds the kernel artifacts on a macOS toolchain; some archives arrive
with members whose LC_BUILD_VERSION still says macOS, and ld64 then refuses them
when linking the iOS kernel. Rewriting the platform field in place (same size)
is safe: everything else about the object already targets arm64 iOS.
"""
import struct
import sys
import tempfile
import subprocess
import shutil
from pathlib import Path

LC_BUILD_VERSION = 0x32
PLATFORM_IOS = 2


def patch_macho(data: bytearray) -> int:
    if len(data) < 32:
        return 0
    magic = struct.unpack_from('<I', data, 0)[0]
    if magic != 0xFEEDFACF:
        return 0
    ncmds = struct.unpack_from('<I', data, 16)[0]
    off = 32
    patched = 0
    for _ in range(ncmds):
        if off + 8 > len(data):
            break
        cmd, size = struct.unpack_from('<II', data, off)
        if size < 8:
            break
        if cmd == LC_BUILD_VERSION and size >= 16:
            platform = struct.unpack_from('<I', data, off + 8)[0]
            if platform != PLATFORM_IOS:
                struct.pack_into('<I', data, off + 8, PLATFORM_IOS)
                patched += 1
        off += size
    return patched


def patch_file(path: Path) -> int:
    data = bytearray(path.read_bytes())
    changed = patch_macho(data)
    if changed:
        path.write_bytes(data)
    return changed


def patch_archive(path: Path) -> int:
    with tempfile.TemporaryDirectory() as tmp:
        tmpdir = Path(tmp)
        subprocess.run(['/usr/bin/ar', '-x', str(path.resolve())], cwd=tmpdir, check=True)
        total = 0
        for member in tmpdir.iterdir():
            try:
                total += patch_file(member)
            except Exception:
                continue
        members = sorted(p.name for p in tmpdir.iterdir())
        if not members:
            return 0
        if path.exists():
            path.unlink()
        subprocess.run(['/usr/bin/ar', '-rcs', str(path.resolve()), *members], cwd=tmpdir, check=True)
        return total


def main() -> None:
    total = 0
    for arg in sys.argv[1:]:
        path = Path(arg)
        if not path.is_file():
            continue
        try:
            if path.suffix == '.a':
                total += patch_archive(path)
            elif path.suffix == '.o':
                total += patch_file(path)
        except Exception as exc:
            print(f'platform patch skipped {path}: {exc}', flush=True)
    if total:
        print(f'patched {total} Mach-O load commands to iOS', flush=True)


if __name__ == '__main__':
    main()
