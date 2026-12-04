"""Build on the target OS. Never uploads, installs globally, or invents release URLs."""
from __future__ import annotations
import argparse
import importlib.metadata
import importlib.util
import json
import os
import shutil
import ssl
import stat
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from photobook.core import file_hash, write
from photobook.runtime import RESOURCES, platform_tag


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--release-base-url', help='Actual HTTPS asset directory, e.g. a published version URL')
    parser.add_argument('--local-manifest', action='store_true', help='Create a private skill copy for local installation testing')
    parser.add_argument('--dist-root', type=Path, default=ROOT/'dist', help='独立构建目录')
    args = parser.parse_args()
    dist=args.dist_root.resolve()
    dist.mkdir(parents=True,exist_ok=True)
    if not (RESOURCES / 'fonts/NotoSansSC-Regular.ttf').is_file():
        subprocess.run([sys.executable, str(ROOT / 'scripts/prepare_font.py')], check=True)
    build = ROOT / 'build'; build.mkdir(exist_ok=True)
    write(RESOURCES/'build-provenance.json',dict(version='0.3.0',platform=platform_tag(),
        source_sha256={p.name:file_hash(p) for p in sorted((ROOT/'src/photobook').glob('*.py'))}))
    os.environ['PYINSTALLER_CONFIG_DIR'] = str(build / 'pyinstaller-cache')
    command = [sys.executable, '-m', 'PyInstaller', '--noconfirm', '--onedir', '--name', 'photobook-engine',
               '--paths', str(ROOT / 'src'), '--distpath', str(dist), '--workpath', str(build / 'engine'),
               '--specpath', str(build), '--add-data', f'{RESOURCES / "*.json"}:photobook/resources',
               '--add-data', f'{RESOURCES / "LICENSE.CLIP.txt"}:photobook/resources',
               '--add-data', f'{RESOURCES / "fonts/NotoSansSC-Regular.ttf"}:photobook/resources/fonts',
               '--add-data', f'{RESOURCES / "fonts/LICENSE.NotoSansSC.txt"}:photobook/resources/fonts',
               '--add-data', f'{ROOT / "src/photobook/web"}:photobook/web', '--copy-metadata', 'numpy',
               '--copy-metadata', 'pillow', '--copy-metadata', 'reportlab', '--copy-metadata', 'pymupdf',
               '--hidden-import', 'photobook.driver', '--hidden-import', 'photobook.review',
               '--hidden-import', 'photobook.layout', '--hidden-import', 'photobook.models',
               '--hidden-import', 'photobook.publish', '--exclude-module', 'pytest',
               '--exclude-module', 'tkinter', '--exclude-module', 'matplotlib',
               '--exclude-module','pymupdf.layout','--exclude-module','pymupdf4llm',
               '--exclude-module','onnxruntime', '--exclude-module','torch', '--exclude-module','scipy']
    # Some Python distributions load an additional trust-policy file when
    # constructing SSLContext. Preserve it beside the frozen ssl module.
    trust_policy = Path(ssl.__file__).with_name('codex-rejected-cas.pem')
    if trust_policy.is_file():
        command.extend(['--add-data', f'{trust_policy}:.'])
    command.append(str(ROOT / 'scripts/engine_entry.py'))
    subprocess.run(command, check=True, cwd=ROOT)
    folder = dist / 'photobook-engine'
    # Keep licenses in the runtime, never as an extra user photo-book artifact.
    licenses = folder / 'licenses'; licenses.mkdir(exist_ok=True)
    shutil.copy2(ROOT / 'THIRD_PARTY_NOTICES.md', licenses)
    shutil.copy2(ROOT / 'LICENSE', licenses / 'LICENSE.travel-photobook')
    (folder / 'CORRESPONDING_SOURCE.txt').write_text(
        'Travel Photo Book 0.3.0 — GNU AGPL-3.0-only\n'
        'Source project: https://github.com/wayneLin0525/travel-photobook-skill\n'
        'Dependency versions: runtime-environment.json; dependency notices: licenses/\n', encoding='utf-8')
    distributions = []
    for distribution in importlib.metadata.distributions():
        name = distribution.metadata.get('Name', 'unknown')
        distributions.append(dict(name=name, version=distribution.version))
        for relative in distribution.files or []:
            if any(part.lower().startswith(('license', 'copying', 'notice')) for part in relative.parts):
                path = Path(distribution.locate_file(relative))
                if path.is_file():
                    dest = licenses / name / str(relative).replace('..', '_')
                    dest.parent.mkdir(parents=True, exist_ok=True); shutil.copy2(path, dest)
    write(folder / 'runtime-environment.json', dict(platform=platform_tag(), python=sys.version, packages=distributions))
    archive = dist / f'photobook-engine-0.3.0-{platform_tag()}.zip'
    with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED) as z:
        for path in sorted(folder.rglob('*')):
            name = path.relative_to(folder.parent).as_posix()
            if path.is_symlink() and sys.platform == 'darwin':
                # PyInstaller's macOS bundle loads these aliases. Store the link,
                # not a second compressed copy of the signed target library.
                resolved = path.resolve(strict=True)
                if not resolved.is_relative_to(folder.resolve()):
                    raise ValueError(f'Runtime link leaves bundle: {name}')
                info = zipfile.ZipInfo(name)
                info.create_system = 3
                info.external_attr = (stat.S_IFLNK | 0o777) << 16
                z.writestr(info, os.path.relpath(resolved, path.parent))
            elif path.is_file():
                z.write(path, name)
    digest = file_hash(archive)
    metadata = dict(filename=archive.name, sha256=digest, bytes=archive.stat().st_size,
                    platform=platform_tag(), version='0.3.0', model_included=False)
    if sys.platform == 'darwin':
        import platform
        from macos_minimum import minimum_macos
        metadata['minimum_macos'] = minimum_macos(folder, platform.machine())
    write(archive.with_suffix('.json'), metadata)
    if args.release_base_url:
        if not args.release_base_url.startswith('https://'):
            parser.error('release-base-url必须为真实HTTPS地址')
        skill = ROOT / 'skills/travel-photobook'
        url = args.release_base_url.rstrip('/') + '/' + archive.name
    elif args.local_manifest:
        skill = dist / 'local-test-skill/travel-photobook'
        shutil.copytree(ROOT / 'skills/travel-photobook', skill, dirs_exist_ok=True)
        url = archive.as_uri()
    else:
        skill = None
    if skill:
        prefix = skill / 'assets/runtime' / platform_tag(); prefix.parent.mkdir(parents=True, exist_ok=True)
        if 'minimum_macos' in metadata:
            prefix.with_suffix('.minos').write_text(metadata['minimum_macos'] + '\n', encoding='utf-8')
        prefix.with_suffix('.url').write_text(url + '\n', encoding='utf-8')
        prefix.with_suffix('.sha256').write_text(digest + '\n', encoding='utf-8')
    print(json.dumps(dict(archive=str(archive), sha256=digest, bytes=archive.stat().st_size,
                          skill=str(skill) if skill else None), ensure_ascii=False))

if __name__ == '__main__':
    main()
