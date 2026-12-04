"""Replay a reviewed public sample through the release CLI, verifying pages before delivery."""
import base64
import hashlib
from io import BytesIO
import json
from pathlib import Path
import re
import shutil

from PIL import Image, ImageChops, ImageStat
import pymupdf


def compare_pages(job, task, baseline):
    actual = task['page_images']
    assert len(actual) == len(baseline['proofs'])
    for page, raster in zip(actual, baseline['proofs']):
        with Image.open(BytesIO(base64.b64decode(raster))) as reference, Image.open(job / page) as rendered:
            thumbnail = rendered.convert('RGB').resize(reference.size, Image.Resampling.LANCZOS)
            difference = ImageChops.difference(thumbnail, reference)
            assert max(ImageStat.Stat(difference).rms) < 3, f'Changed page: {page}'
    texts = []
    for key in ('design_pdf', 'cover_pdf'):
        with pymupdf.open(job / task['context'][key]) as pdf:
            texts.extend(page.get_text().strip() for page in pdf)
    assert texts == baseline['texts'], 'Rendered PDF text changed'


def replay(call, job, baseline, destination):
    visited = set()
    for _ in range(80):
        status = call('advance', job)
        assert not status.get('error'), status
        if status['state'] == 'PROGRESS':
            continue
        if status['state'] == 'READY_TO_DELIVER':
            break
        assert status['state'] in ('NEEDS_LOCATION', 'NEEDS_VISION'), status
        task = json.loads(Path(status['task']).read_text(encoding='utf-8'))
        tid = task['task_id']
        assert tid not in visited
        visited.add(tid)
        if task['stage'] == 'qa':
            compare_pages(job, task, baseline)
        answer = dict(baseline['answers'][tid], task_id=tid, seen_photo_ids=task['photo_ids'],
                      seen_artifacts=task['contact_sheets'] + task['page_images'],
                      reviewer=dict(kind='visual_model', name='Codex (recorded public sample review)',
                                    session='public-sample-review'),
                      evidence_note='回放已审阅的固定公开样图，输入 SHA-256 固定，页面复核须同时匹配已审缩略图和 PDF 文字。')
        response = job / 'recorded-review.json'
        response.write_text(json.dumps(answer, ensure_ascii=False), encoding='utf-8')
        assert call('submit-review', job, response)['state'] == 'REVIEW_SUBMITTED'
    assert visited == set(baseline['answers']), 'Incomplete review'
    result = call('deliver', job)
    assert result['state'] == 'COMPLETE'
    assert {p.name for p in destination.iterdir()} == {'照片书.pdf', '照片书.html', '跨页总览.jpg'}
    with pymupdf.open(result['pdf']) as pdf, Image.open(result['overview']) as overview:
        assert len(pdf) == len(baseline['proofs']) and overview.format == 'JPEG'
        overview.verify()
    html = Path(result['html']).read_text(encoding='utf-8')
    book = json.loads(re.search(r'<script type="application/json" id="book-data">(.*?)</script>', html, re.S)[1])
    assert book['pageCount'] + 1 == len(baseline['proofs'])
    assert not re.search(r'<(?:script|link)[^>]+(?:src|href)=["\x27]https?://', html)
    print(f'{destination.name}: checked public book PDF, offline HTML and overview', flush=True)


def check_public_book(call, base, examples):
    fixture = json.loads(Path(__file__).with_name('public-book-review.json').read_text(encoding='utf-8'))
    source = base / '公开样书'
    source.mkdir()
    for name, digest in fixture['sources'].items():
        origin = examples / ('editorial.jpg' if name == 'z-copy.jpg' else name)
        assert hashlib.sha256(origin.read_bytes()).hexdigest() == digest
        shutil.copyfile(origin, source / name)
    out = base / '纪实风样书'
    jobs = base / '公开测试任务'
    job = Path(call('start', source, '--output', out, '--work-root', jobs)['job'])
    replay(call, job, fixture['doc'], out)
    out = base / '杂志风样书'
    variant = Path(call('restyle', job, '--style', 'magazine', '--output', out, '--work-root', jobs)['job'])
    replay(call, variant, fixture['mag'], out)
