"""Exercise the installed candidate using only OS tools and the bundled engine."""
import argparse
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile

from PIL import Image
import pillow_heif

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--probe-model', action='store_true', help='Download and run the pinned CPU model')
    parser.add_argument('--dist-root', type=Path, default=ROOT / 'dist')
    args = parser.parse_args()
    dist = args.dist_root.resolve()
    with tempfile.TemporaryDirectory() as temp:
        base = Path(temp).resolve() / '兼容性 验证'
        source = base / '照片'
        source.mkdir(parents=True)
        pillow_heif.register_heif_opener()
        image = Image.new('RGB', (320, 240), '#42676a')
        image.save(source / '照片.jpg')
        heic = source / '旅行.heic'
        image.save(heic, format='HEIF')
        env = dict(os.environ)
        for key in ('PYTHONPATH', 'PYTHONHOME', 'VIRTUAL_ENV', 'PHOTOBOOK_ENGINE',
                    'PHOTOBOOK_FONT', 'PHOTOBOOK_METADATA', 'PHOTOBOOK_EXIFTOOL'):
            env.pop(key, None)
        cache = base / '缓存'
        env.update(PHOTOBOOK_ALLOW_LOCAL_RELEASE='1', PHOTOBOOK_CACHE=str(cache))
        scripts = dist / 'local-test-skill/travel-photobook/scripts'
        if sys.platform == 'win32':
            system = Path(os.environ['SystemRoot']) / 'System32'
            env['PATH'] = os.pathsep.join(map(str, (system, system.parent)))
            shell = system / 'WindowsPowerShell/v1.0/powershell.exe'
            launcher = [str(shell), '-NoProfile', '-NonInteractive', '-File', str(scripts / 'photobook.ps1')]
        else:
            env['PATH'] = '/usr/bin:/bin'
            launcher = ['/bin/sh', str(scripts / 'photobook.sh')]

        def invoke(*arguments):
            result = subprocess.run(launcher + list(map(str, arguments)), env=env, capture_output=True,
                                    encoding='utf-8', errors='replace')
            if result.returncode:
                raise RuntimeError(result.stderr + result.stdout)
            return json.loads(result.stdout)

        doctor = invoke('doctor')
        assert doctor['state'] == 'READY', doctor
        font = Path(next(c['path'] for c in doctor['checks'] if c['name'] == 'font'))
        assert font.is_file() and cache in font.parents, font
        job = Path(invoke('start', source, '--output', base / '交付', '--work-root', base / '任务')['job'])
        scan = invoke('advance', job)
        assert scan['stage'] == 'scan', scan
        heads = json.loads((job / 'heads.json').read_text(encoding='utf-8'))
        snapshot = json.loads((job / 'stages/scan' / heads['scan'] / 'snapshot.json').read_text(encoding='utf-8'))
        assert snapshot['implementation'] and snapshot['data']['metadata_reader'] == 'pillow-exif-v1'
        assert {p['path'] for p in snapshot['data']['photos'] if p['state'] in ('keep', 'review') and p.get('preview')} == {'照片.jpg', '旅行.heic'}
        report = dict(platform=doctor['platform'], os_version=platform.platform(), bootstrap='passed',
                      tested_formats=['JPEG', 'HEIC'], desktop_host_test=False, clean_os_test=False)
        if args.probe_model:
            probe = invoke('doctor', '--probe-image', heic)['model_probe']
            assert probe['shape'] == [1, 512] and probe['finite'] and probe['normalised'], probe
            report['model_probe'] = probe
        (dist / 'runtime-check.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
        print(json.dumps(report, ensure_ascii=False))


if __name__ == '__main__':
    main()
