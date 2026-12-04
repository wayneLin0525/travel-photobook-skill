"""Build a portable skill ZIP, including the flat WorkBuddy marketplace format."""
import argparse
import re
import shutil
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--platform', choices=['generic', 'workbuddy', 'workbuddy-market'], default='generic')
    parser.add_argument('--author', help='Required for WorkBuddy marketplace metadata')
    parser.add_argument('--version', default='0.3.0', help='Skill distribution version, including an optional prerelease suffix')
    args = parser.parse_args()
    if not re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z]+(?:[.-][0-9A-Za-z]+)*)?', args.version):
        parser.error('无效的技能包版本号')
    workbuddy = args.platform in ('workbuddy', 'workbuddy-market')
    marketplace = args.platform == 'workbuddy-market'
    if workbuddy and not args.author:
        parser.error('WorkBuddy 技能包需要真实作者名称')
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp) / 'travel-photobook'
        shutil.copytree(ROOT / 'skills/travel-photobook', folder,
                        ignore=shutil.ignore_patterns('__pycache__', '*.pyc', '.DS_Store', '__MACOSX'))
        for manifest in (folder / 'assets/runtime').glob('*.url'):
            if '/v0.2.2/' in manifest.read_text(encoding='utf-8'):
                parser.error('双模板发行包需要 0.3.0 引擎清单，请先使用新引擎的真实发行地址构建。')
        shutil.copy2(ROOT / 'LICENSE', folder / 'LICENSE')
        if workbuddy:
            import yaml
            path = folder / 'SKILL.md'; text = path.read_text(encoding='utf-8')
            _, header, body = text.split('---', 2)
            data = yaml.safe_load(header)
            data.update(display_name='旅行照片书', display_name_en='Travel Photo Book',
                        description_zh=data['description'], description_en='Turn a travel photo folder into a curated PDF, an offline flipbook HTML and a spread overview image.',
                        version=args.version, author=args.author)
            path.write_text('---\n' + yaml.safe_dump(data, allow_unicode=True, sort_keys=False) + '---' + body, encoding='utf-8')
        archive_root = folder.parent
        if marketplace:
            # Count levels from the ZIP root, where SKILL.md must be visible.
            archive_root = folder
            shutil.rmtree(folder / 'agents')
            manifests = folder / 'assets/runtime'
            for manifest in manifests.iterdir():
                manifest.rename(folder / 'scripts' / f'runtime-{manifest.name}')
            manifests.rmdir()
            manifests.parent.rmdir()
        files = [path for path in sorted(folder.rglob('*')) if path.is_file()]
        if marketplace:
            too_deep = [str(path.relative_to(archive_root)) for path in files
                        if len(path.relative_to(archive_root).parts) > 2]
            if too_deep:
                parser.error('WorkBuddy 开放平台包存在多层子目录：' + ', '.join(too_deep))
        destination = ROOT / 'dist' / f'travel-photobook-{args.version}-{args.platform}.zip'
        destination.parent.mkdir(exist_ok=True)
        with zipfile.ZipFile(destination, 'w', zipfile.ZIP_DEFLATED) as z:
            for path in files:
                z.write(path, path.relative_to(archive_root).as_posix())
        print(destination)

if __name__ == '__main__':
    main()
