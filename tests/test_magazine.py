from collections import Counter
from copy import deepcopy

import pytest

from photobook.core import Run,WorkflowError,read
from photobook.driver import restyle
from photobook.layout import validate_plan
from photobook.magazine import catalogue,check_printed_text,propose
from photobook.review import prepare
from photobook.web_export import surfaces
from tests.test_editorial_layout import planned


def test_magazine_catalogue_and_odd_spreads():
    assert Counter(len(layout['frames']) for layout in catalogue().values())=={1:16,2:24,3:40,4:46}
    for n in (1,3,5):
        records=surfaces(n)
        assert len(records)%2==0 and records[-1]['kind']=='back'
        assert [r['pdf_page'] for r in records if r['kind']=='page']==list(range(1,n+1))
        assert records[-2]['pdf_page']==n


def test_restyle_starts_at_layout_without_changing_original(planned,tmp_path):
    before=planned.heads()
    result=restyle(planned.root,style='magazine',pages=5,output=tmp_path/'other-book',work_root=tmp_path/'jobs')
    variant=Run(result['job'])
    assert planned.heads()==before and variant.heads()['story']==before['story']
    assert variant.config['pages']==planned.config['pages'] and variant.config['layout_pages']==5
    assert variant.config['width_mm']==180 and variant.config['height_mm']==240
    draft=propose(variant)
    validate_plan(variant,draft)
    folder=prepare(variant,'layout')
    example=read(folder/'layout-0001.answer.example.json')
    assert example['cover_photo_id']==planned.snapshot('layout')['data']['cover_photo_id']
    assert [i['photo_id'] for p in draft['pages'] for i in p['items']]==variant.snapshot('story')['data']['selected']
    assert len(draft['pages'])==5
    invalid=deepcopy(draft)
    invalid['pages'].reverse()
    for i,p in enumerate(invalid['pages'],1):p['number']=i
    with pytest.raises(WorkflowError,match='故事顺序'):validate_plan(variant,invalid)
    variant.config['layout_pages']=1
    with pytest.raises(WorkflowError,match='指定了 1 页'):propose(variant)


def test_magazine_rejects_unapproved_text(planned,tmp_path):
    result=restyle(planned.root,style='magazine',pages=5,output=tmp_path/'book',work_root=tmp_path/'jobs')
    run=Run(result['job'])
    plan=propose(run)
    first=plan['pages'][0]
    first.update(caption='机翼外的天边还亮着。',text_sources=[first['items'][0]['photo_id']])
    with pytest.raises(WorkflowError,match='只印模板'):validate_plan(run,plan)
    del first['caption']
    plan['cover_caption']='旅行随笔'
    with pytest.raises(WorkflowError,match='封面没有图注栏'):validate_plan(run,plan)
    del plan['cover_caption']
    plan['cover_subtitle']='旅行随笔'
    with pytest.raises(WorkflowError,match='下方留白'):validate_plan(run,plan)


def test_magazine_print_check_rejects_an_extra_footer():
    import pymupdf
    with pymupdf.open() as pdf:
        page=pdf.new_page()
        check_printed_text(page,'')
        page.insert_text((40,100),'IN FRAME')
        check_printed_text(page,'IN FRAME')
        page.insert_text((40,800),'Extra footer')
        with pytest.raises(WorkflowError,match='文字与模板不符'):
            check_printed_text(page,'IN FRAME')


def test_cover_scores_and_stable_hero_ties(tmp_path):
    from types import SimpleNamespace
    import numpy as np
    from PIL import Image
    from photobook.magazine_cover import quality, select_cover

    image = Image.fromarray(np.random.default_rng(4).integers(30, 225, (520, 600, 3), dtype=np.uint8))
    image.save(tmp_path/'test.png')
    assert quality(image.copy()) == 1
    assert quality(image.resize((255,512))) is None
    assert quality(Image.new('RGB',(512,512),'white')) is None
    photos = {pid:dict(path='test.png',sha256=pid) for pid in ['first','main','later']}
    run = SimpleNamespace(config={},root=tmp_path,source=tmp_path,photos=lambda:photos,
                          snapshot=lambda stage:{'data':{'decisions':[dict(photo_id=p,role='hero') for p in ['main','later']]}})
    assert select_cover(run, list(photos)) == 'main'
    assert select_cover(run, ['first','later','main']) == 'later'


def test_magazine_title_candidates():
    from photobook.magazine_cover import candidates
    hami=('哈密','新疆','中国')
    altay=('阿勒泰','新疆','中国')
    paris=('巴黎','','法国')
    london=('伦敦','','英国')
    assert candidates([hami,altay],True,9)[0] == '在新疆的 9 天'
    assert candidates([hami],True,1)[0] == '哈密一日游'
    assert candidates([hami],True,None)[0] == '在哈密走走'
    assert candidates([paris,london],True,None)[0] == '从巴黎到伦敦'
    assert candidates([paris,london,paris],True,None) == ['一路风景']
    assert candidates([paris,london],False,None) == ['一路风景']
    assert candidates([('京都','','日本'),('东京','','日本')],True,6)[0] == '日本六日游'
    assert candidates([('','','')],False,None) == []


def test_refresh_and_restyle_use_separate_cover_decisions(planned,tmp_path):
    story = planned.snapshot('story')['revision']
    plain=Run(restyle(planned.root,style='magazine',output=tmp_path/'plain',work_root=tmp_path/'jobs')['job'])
    fresh=Run(restyle(planned.root,style='magazine',refresh_cover=True,output=tmp_path/'fresh',work_root=tmp_path/'jobs')['job'])
    assert plain.config['inherited_book_title'] == planned.snapshot('layout')['data'].get('cover_title',planned.config['title'])
    assert 'inherited_book_title' not in fresh.config and 'cover_photo_id' not in fresh.config
    assert fresh.snapshot('story')['revision'] == story == plain.snapshot('story')['revision']
    draft=propose(fresh)
    with pytest.raises(WorkflowError,match='视觉复核'):validate_plan(fresh,draft)
    candidate=fresh.snapshot('story')['data']['selected'][-1]
    draft.update(cover_photo_id=candidate,cover_crop=[0,0,1,1],cover_shortlist=[
        dict(photo_id=candidate,scene='destination_view',observed='山景与聚落',trip_reason='介绍山城旅行的环境',framing='full')])
    validate_plan(fresh,draft)
    draft['cover_photo_id']=next(pid for pid in fresh.snapshot('story')['data']['selected'] if pid!=draft['cover_photo_id'])
    with pytest.raises(WorkflowError,match='选片规则'):validate_plan(fresh,draft)


def test_title_requires_visited_stops_and_reviewed_trip_boundaries():
    from types import SimpleNamespace
    from photobook.magazine_cover import naming
    dates=['2026:09:24 10:00:00','2026:09:26 10:00:00','2026:10:02 10:00:00']
    photos={str(i):dict(preview='p',metadata=dict(DateTimeOriginal=d,OffsetTimeOriginal='+08:00'))
            for i,d in enumerate(dates)}
    records=[dict(photo_id=str(i),visited=(i!=1),kind='airborne' if i==1 else 'ground',
                  city=city,city_status='confirmed',place_status='unknown',place=None)
             for i,city in enumerate(['乌鲁木齐','途中城市','阿勒泰'])]
    run=SimpleNamespace(config=dict(location_required=True,font='resource:NotoSansSC-Regular'),
                        photos=lambda:photos,snapshot=lambda stage:{'data':{'records':records}})
    regions={r['city']:dict(province='新疆',country='中国',basis='核实城市归属') for r in records if r['visited']}
    evidence=dict(regions=regions)
    assert naming(run,evidence)=='在新疆走走'
    evidence['journey']=dict(start='0',end='2',basis='核实去程和返程')
    assert naming(run,evidence)=='在新疆的 9 天'
    del photos['2']['metadata']['OffsetTimeOriginal']
    assert naming(run,evidence)=='在新疆走走'
    records.clear()
    assert naming(run,{})=='这趟旅行'
    assert naming(run,{'journey':dict(start='0',basis='确认出发')})=='九月出游'


def test_travel_cover_prefers_reviewed_scenery_excludes_event_details(tmp_path):
    from types import SimpleNamespace
    from photobook.core import write
    from photobook.magazine_cover import select_cover

    ids = ['butcher', 'portrait', 'day', 'sunset']
    photos = {pid:dict(sha256=pid) for pid in ids}
    run = SimpleNamespace(root=tmp_path,config={'cover_policy':'travel_scene'},photos=lambda:photos)
    for pid in ids:
        write(tmp_path/'cache/cover-quality-v1'/f'{pid}.json', 1.0)
    def row(pid,scene):
        return dict(photo_id=pid,scene=scene,observed='可辨认的街区和山体',trip_reason='呼应山城主题',framing='square')
    nominations = [row('portrait','people_in_place'),row('sunset','destination_view'),row('day','destination_view')]
    assert select_cover(run, ids, nominations) == 'sunset'
    write(tmp_path/'cache/cover-quality-v1/sunset.json', None)
    assert select_cover(run, ids, nominations) == 'day'
    write(tmp_path/'cache/cover-quality-v1/day.json', None)
    assert select_cover(run, ids, nominations) == 'portrait'
    write(tmp_path/'cache/cover-quality-v1/portrait.json', None)
    assert select_cover(run, ids, nominations) == 'sunset'
    with pytest.raises(WorkflowError,match='环境信息'):
        select_cover(run,ids,[row('butcher','food_detail')])
    with pytest.raises(WorkflowError,match='不同的入选照片'):
        select_cover(run,ids,[row('missing','destination_view')])
