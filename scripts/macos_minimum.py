"""Measure the highest macOS deployment target among the shipped native binaries."""
from pathlib import Path
import subprocess

MACH_O_MAGIC = {bytes.fromhex(h) for h in (
    'feedface', 'cefaedfe', 'feedfacf', 'cffaedfe', 'cafebabe', 'bebafeca', 'cafebabf', 'bfbafeca',
)}


def minimum_macos(folder: Path, arch: str) -> str:
    binaries = []
    for path in folder.rglob('*'):
        if path.is_symlink() or not path.is_file():
            continue
        with path.open('rb') as stream:
            if stream.read(4) in MACH_O_MAGIC:
                binaries.append(path)
    versions = []
    for offset in range(0, len(binaries), 32):
        result = subprocess.run(['otool', '-arch', arch, '-l', *binaries[offset:offset + 32]],
                                check=True, capture_output=True, text=True)
        field = None
        for line in result.stdout.splitlines():
            parts = line.split()
            if len(parts) != 2:
                continue
            key, value = parts
            if key == 'cmd':
                field = {'LC_BUILD_VERSION': 'minos', 'LC_VERSION_MIN_MACOSX': 'version'}.get(value)
            elif key == field:
                versions.append(tuple(map(int, value.split('.'))))
                field = None
    if not versions:
        raise ValueError(f'No macOS deployment target found for {arch} in {folder}')
    return '.'.join(map(str, max(versions)))
