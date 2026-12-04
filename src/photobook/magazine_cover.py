"""Deterministic magazine cover selection and naming from reviewed travel evidence."""
from itertools import groupby

import cv2
import numpy as np
from PIL import Image
from reportlab.pdfbase import pdfmetrics

from .core import read, require, write
from .images import open_photo, time_value


def quality(image):
    image.thumbnail((512, 512), Image.Resampling.LANCZOS)
    if min(image.size) < 256 or max(image.size) < 512:
        return None
    gray = cv2.cvtColor(np.asarray(image), cv2.COLOR_RGB2GRAY)
    variance = cv2.Laplacian(gray, cv2.CV_64F)[1:-1, 1:-1].var()
    if variance < 8:
        return None
    extreme = max((gray <= 5).mean(), (gray >= 250).mean())
    return float(min(variance / 300, 1) - (0.2 if extreme >= .85 else 0))


def photo_quality(run, photo):
    path = run.root / 'cache/cover-quality-v1' / (photo['sha256'] + '.json')
    if path.exists():
        return read(path)
    score = quality(open_photo(run.source / photo['path']))
    write(path, score)
    return score


def visual_cover(run):
    return run.config.get('cover_policy') == 'travel_scene' and not run.config.get('cover_photo_id')


def select_cover(run, selected, shortlist=None):
    inherited = run.config.get('cover_photo_id')
    if inherited:
        require(inherited in selected, '沿用的封面必须属于书稿')
        return inherited
    photos = run.photos()
    if visual_cover(run):
        require(isinstance(shortlist, list) and 1 <= len(shortlist) <= 3,
                '封面需要视觉复核：从整本入选照片中比较并提名 1–3 张能够代表本次旅行的场景照')
        tiers = {'destination_view': 2, 'people_in_place': 1, 'travel_scene': 0}
        seen = set()
        ranking = []
        for row in shortlist:
            require(isinstance(row, dict), '封面候选格式不符')
            pid = row.get('photo_id')
            require(isinstance(pid, str) and pid in selected and pid not in seen, '封面候选必须是不同的入选照片')
            require(isinstance(row.get('scene'), str) and row['scene'] in tiers, '封面候选必须是有环境信息的旅行场景')
            require(all(isinstance(row.get(k), str) and row[k].strip() for k in ('observed', 'trip_reason')),
                    '每张封面候选都要说明实际画面和它与全程的关系')
            require(row.get('framing') in ('square', 'full'), '候选须复核方窗并选择方裁或全图')
            seen.add(pid)
            score = photo_quality(run, photos[pid])
            ranking.append((score is not None, tiers[row['scene']], -len(ranking), pid))
        return max(ranking)[-1]
    # Existing jobs retain the cover rule they were created with.
    heroes = {r['photo_id'] for r in run.snapshot('event_select')['data']['decisions'] if r.get('role') == 'hero'}
    winner, best = selected[0], (-1, False)
    for pid in selected:
        score = photo_quality(run, photos[pid])
        if score is not None and (score, pid in heroes) > best:
            best, winner = (score, pid in heroes), pid
    return winner


def visits(run):
    if not run.config.get('location_required'):
        return []
    return [r for r in run.snapshot('locate')['data']['records'] if r['visited']
            and r['kind'] in ('ground', 'airport')]


def number(n):
    digits = '零一二三四五六七八九'
    if n < 10:
        return digits[n]
    if n >= 100:
        return str(n)
    return (digits[n // 10] if n >= 20 else '') + '十' + (digits[n % 10] if n % 10 else '')


def candidates(stops, ordered, days):
    if not stops or any(not any(s) for s in stops):
        return []
    cities, provinces, countries = zip(*stops)
    def shared(names):
        return names[0] if len(set(names)) == 1 else ''
    def place(names):
        result = []
        for name in dict.fromkeys(filter(None, names)):
            if days:
                if days >= 8:
                    result.append(f'在{name}的 {days} 天')
                result.append(f'{name}{number(days)}日游')
            result.extend((f'在{name}走走', name+'游记', name+'回忆'))
        return result

    def route(index):
        groups = [(key, list(group)) for key, group in groupby(stops, key=lambda s: s[index])]
        if ordered and len(groups) == 2:
            sides = [[shared([s[0] for s in rows]), parent] for parent, rows in groups]
            return [f'从{a}到{b}' for a in sides[0] for b in sides[1] if a and b and a != b] + ['一路风景']
        return ['一路风景']

    if all(countries) and len(set(countries)) > 1:
        return route(2)
    if shared(cities) and len(set(filter(None, provinces))) <= 1 and len(set(filter(None, countries))) <= 1:
        return place([cities[0], shared(provinces), shared(countries) if shared(countries) != '中国' else ''])
    if all(provinces) and shared(countries) in ('中国', ''):
        if shared(provinces):
            return place([provinces[0]])
        return route(1) if len(set(filter(None, cities))) <= 2 else ['一路风景']
    if shared(countries) and countries[0] != '中国':
        return place([countries[0]])
    return []


def naming(run, evidence):
    inherited = run.config.get('inherited_book_title')
    if inherited:
        return inherited
    require(isinstance(evidence, dict), '缺少命名依据')
    photos = run.photos()
    records = visits(run)
    # Use every confirmed visit, including stops whose pictures were omitted from the book.
    places = evidence.get('regions', {})
    require(isinstance(places, dict), '地区归属应按已核实的地名填写')
    stops = []
    keys = set()
    for record in records:
        city = record['city'] if record['city_status'] == 'confirmed' else ''
        key = city or (record['place'] if record['place_status'] == 'confirmed' else '')
        keys.add(key)
        region = places.get(key, {})
        require(isinstance(region, dict), '地区归属格式错误')
        province, country = region.get('province', ''), region.get('country', '')
        require(all(isinstance(v, str) for v in (province, country)), '地区名称格式错误')
        require(not (province or country) or (key and region.get('basis')), '省区或国家缺少核实依据')
        city_name = city.removesuffix('市') if len(city) > 2 else city
        stops.append((time_value(photos[record['photo_id']]), (city_name, province, country)))
    require(set(places) <= keys, '地区归属引用了未确认的到访地')
    timed = all(t and t.utcoffset() is not None for t, _ in stops)
    if timed:
        stops.sort(key=lambda item: item[0])
    ordered = timed and all(t1 != t2 or s1 == s2 for (t1,s1),(t2,s2) in zip(stops,stops[1:]))
    dates = [d for p in photos.values() if p.get('preview') and (d := time_value(p)) is not None]
    months = {d.month for d in dates}
    month = next(iter(months)) if len(months) == 1 else None
    days = None
    boundary = evidence.get('journey', {})
    require(isinstance(boundary, dict), '行程边界格式错误')
    if boundary:
        start_id, end_id = boundary.get('start'), boundary.get('end')
        require(start_id in photos and boundary.get('basis'), '出发日期须引用照片及行程证据')
        start = time_value(photos[start_id])
        require(start is not None, '出发照片没有拍摄日期')
        month = start.month
        if end_id:
            require(end_id in photos, '返程照片引用无效')
            end = time_value(photos[end_id])
            if end and end.utcoffset() is not None and start.utcoffset() == end.utcoffset() and end >= start:
                days = (end.date() - start.date()).days + 1
    fallback = f'{number(month)}月出游' if month else '这趟旅行'
    from .layout import font_setup
    font_setup(run.config['font'])
    for title in candidates([s for _, s in stops], ordered, days) + [fallback]:
        if pdfmetrics.stringWidth(title, 'BookFont', 10) <= 100:
            return title
    return fallback
