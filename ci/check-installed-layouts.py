"""Regression for packaged renderers. Fixtures and their review records stay in CI."""
from pathlib import Path
import json
import os
import subprocess
import sys
import tempfile

import pymupdf
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from public_book import check_public_book
from photobook.core import Run, read, write
from photobook.driver import restyle
from photobook.magazine import propose
from photobook.review import prepare, submit, finish
from tests.fixtures import config, make_photos, complete, envelope


def main():
    skill = Path(sys.argv[1]).resolve()
    if os.name == 'nt':
        launcher = ['powershell.exe', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass',
                    '-File', str(skill / 'scripts/photobook.ps1')]
    else:
        launcher = ['/bin/sh', str(skill / 'scripts/photobook.sh')]
    env = dict(os.environ)
    for key in ('PYTHONHOME', 'PYTHONPATH', 'VIRTUAL_ENV', 'PHOTOBOOK_ENGINE', 'PHOTOBOOK_FONT'):
        env.pop(key, None)

    def packaged(*args):
        subprocess.run([*launcher, *map(str, args)], env=env, check=True, stdout=subprocess.DEVNULL)

    # Reuse the font that actually shipped, including on a machine without a CJK font.
    info = json.loads(subprocess.check_output([*launcher, 'doctor'], env=env, encoding='utf-8'))
    os.environ['PHOTOBOOK_FONT'] = next(c['path'] for c in info['checks'] if c['name'] == 'font')
    with tempfile.TemporaryDirectory() as directory:
        base = Path(directory)
        def call(*args):
            return json.loads(subprocess.check_output([*launcher, *map(str, args)], env=env, encoding='utf-8'))

        check_public_book(call, base, ROOT / 'examples')
        run = Run.create(make_photos(base / '照片', 500), base / '纪实', config())
        packaged('scan', run.root)
        complete(run, 'screen')
        packaged('embed', run.root)
        for stage in ('dedup', 'cluster', 'event_select', 'select', 'story', 'layout'):
            complete(run, stage)

        variant = Run(restyle(run.root, style='magazine', pages=5, output=base / '预览',
                              work_root=base / '任务')['job'])
        folder = prepare(variant, 'layout')
        task = read(folder / 'layout-0001.json')
        answer = folder / 'review-fixture.json'
        write(answer, dict(envelope(task), **propose(variant)))
        submit(variant, folder, answer)
        finish(variant, folder)
        for book in (run, variant):
            packaged('render', book.root)
            data = book.snapshot('render')['data']
            for field, expected in [('cover_pdf', 1), ('design_pdf', len(book.snapshot('layout')['data']['pages']))]:
                with pymupdf.open(book.root / data[field]) as document:
                    assert len(document) == expected
                    assert document[0].get_pixmap().width > 100
            with Image.open(book.root / data['overview']) as overview:
                overview.verify()
            print(json.dumps(dict(style=book.config.get('book_style', 'editorial'), rendered=True,
                                  pages=len(data['page_images'])), ensure_ascii=False))


if __name__ == '__main__':
    main()
