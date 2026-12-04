"""Independent travel magazine layout catalogue, in 600 × 800 design units."""
from functools import lru_cache
from math import ceil, log
from collections import Counter
from .core import read, require
from .magazine_cover import naming, select_cover, visual_cover
from .runtime import RESOURCES

STYLE = 'magazine'
SYSTEM = 'magazine_v1'


@lru_cache(maxsize=1)
def catalogue():
    return {p['id']: p for p in read(RESOURCES / 'travel-magazine.json')['layouts']}


def geometry(box, w, h):
    return [box['x']*w/600, box['y']*h/800, box['width']*w/600, box['height']*h/800]


def layout_for(page):
    layout = catalogue().get(page.get('layout_id'))
    require(layout and len(layout['frames']) == len(page['items']), '杂志版式编号无效或与照片数不符')
    return layout


def choose(items, photos, used, w, h):
    """Compare actual fitted print sizes, protecting the hero and intact subjects."""
    def cost(layout):
        penalty = .12 * used[layout['id']]
        for item, box in zip(items, layout['frames']):
            photo = photos[item['photo_id']]
            aspect = photo['width'] / photo['height']
            _, _, bw, bh = geometry(box, w, h)
            width, height = min(bw, bh*aspect), min(bh, bw/aspect)
            importance = 2 if item['role'] == 'hero' else 1
            penalty += abs(log(aspect/(bw/bh))) + importance * (
                max(0, 36-min(width,height))/10 - .22*log(width*height/(w*h)))
        return penalty
    return min((p for p in catalogue().values() if len(p['frames']) == len(items)), key=cost)


def propose(run):
    require(not run.config.get('required_captions'),'旅行杂志风没有图注栏；需要保留指定文字时，请选择有图注栏的模板')
    story = run.snapshot('story')['data']
    chapters = [c for c in story['chapters'] if c['photo_ids']]
    sizes = [len(c['photo_ids']) for c in chapters]
    minimum = [ceil(n/4) for n in sizes]
    counts = [1 if n<=4 else ceil(n/2.7) for n in sizes]
    target = run.config.get('layout_pages')
    if target is not None:
        require(sum(minimum) <= target <= sum(sizes),
                f'保留全部照片、章节和顺序时可排 {sum(minimum)} 至 {sum(sizes)} 页，指定了 {target} 页')
        counts = minimum.copy()
        while sum(counts) < target:
            i = max((i for i,n in enumerate(sizes) if counts[i]<n), key=lambda i:sizes[i]/counts[i])
            counts[i] += 1
    photos = run.photos()
    roles = {r['photo_id']:r.get('role') for r in run.snapshot('event_select')['data']['decisions']}
    priority = run.must_ids()
    used = Counter()
    pages = []
    for chapter,count in zip(chapters,counts):
        ids = chapter['photo_ids']
        start = 0
        for remaining in range(count,0,-1):
            size = ceil((len(ids)-start)/remaining)
            group = ids[start:start+size]
            start += size
            items = [dict(photo_id=p,role='hero' if p in priority else roles.get(p) or 'narrative',
                          crop=[0,0,1,1],reason='按章节顺序完整呈现照片') for p in group]
            if not any(i['role']=='hero' for i in items):
                items[0]['role']='hero'
            layout = choose(items,photos,used,run.config['width_mm'],run.config['height_mm'])
            used[layout['id']] += 1
            pages.append(dict(number=len(pages)+1,template='magazine',layout_id=layout['id'],items=items,
                              title=chapter['title'],text_sources=group,reason=layout['name']+'，保留章节内的连续画面'))
    plan=dict(design_system=SYSTEM,pages=pages,cover_title=naming(run, {}), naming_evidence={})
    if visual_cover(run):
        plan.update(cover_shortlist=[],cover_photo_id=None)
        return plan
    cover_id = select_cover(run, story['selected'])
    require(cover_id in story['selected'],'指定封面必须在已选书稿中')
    plan['cover_photo_id']=cover_id
    plan['cover_crop']=square_crop(photos[cover_id])
    return plan


def check_printed_text(pdf_page, expected):
    # PDF extraction may separate letters in tracked type or split a wrapped title.
    actual = ''.join(pdf_page.get_text().split())
    require(actual == ''.join(expected.split()),
            f'杂志风 PDF 第 {pdf_page.number+1} 页文字与模板不符，请重新排版并审阅')


def square_crop(photo):
    aspect=photo['width']/photo['height']
    x=max(0,(1-1/aspect)/2)
    y=max(0,(1-aspect)/2)
    return [x,y,1-x,1-y]


def ink_and_paper(pdf, layout, w, h, *, foreground):
    from reportlab.lib.units import mm
    from reportlab.lib.colors import HexColor
    pdf.saveState()
    pdf.scale(w*mm/600,h*mm/800)
    if not foreground:
        pdf.setFillColor(HexColor('#fcfbf8'))
        pdf.rect(0,0,600,800,fill=1,stroke=0)
        if box := layout.get('paper'):
            pdf.setFillColor(HexColor('#e4edea'))
            pdf.rect(box['x'],800-box['y']-box['height'],box['width'],box['height'],fill=1,stroke=0)
    elif ink := layout.get('ink'):
        kind=ink['kind']
        x=ink['x']
        y=800-ink['y']-ink['height']/2
        color=HexColor('#49645f')
        pdf.setFillColor(color)
        pdf.setStrokeColor(color)
        serif=kind in ('quiet','line','smallitalic','journal')
        face='Times-Italic' if serif and kind!='journal' else 'Times-Roman' if serif else 'Helvetica-Bold'
        size=25 if kind=='quiet' else 19 if serif else 13 if kind=='stamp' else 15
        if kind in ('rule','smallrule'):
            pdf.line(x,y,x+23,y)
            x+=32
        elif kind=='line':
            pdf.line(x,y-8,x,y+8)
            x+=10
        elif kind=='journal':
            pdf.rect(x,y-5,10,10)
            x+=19
        elif kind in ('corner','stamp'):
            center = ink['x']+ink['width']/2 if kind=='stamp' else ink['x']+ink['width']-10
            if kind=='stamp':
                pdf.circle(center,y+12,10)
                pdf.circle(center,y+12,1.5,fill=1)
            else:
                pdf.rect(center-8,y+8,16,7)
            textwidth=pdf.stringWidth(ink['text'],face,size)+1.8*(len(ink['text'])-1)
            x=center-textwidth/2 if kind=='stamp' else ink['x']+ink['width']-textwidth
            y-=11
        line=pdf.beginText(x,y-size*.35)
        line.setFont(face,size)
        line.setCharSpace(0 if serif else 1.8)
        line.textOut(ink['text'])
        pdf.drawText(line)
        if kind=='plate':
            x+=pdf.stringWidth(ink['text'],face,size)+len(ink['text'])*1.8+9
            pdf.line(x,y,x+36,y)
    pdf.restoreState()


def cover(pdf, plan, w, h):
    """Warm board, square inset, centered type. Return the printed photo window."""
    from reportlab.lib.colors import HexColor
    from reportlab.lib.units import mm
    pdf.saveState()
    pdf.scale(w*mm/132,h*mm/176)
    pdf.linearGradient(0,176,132,0,[HexColor('#f6f0e5'),HexColor('#eae1d0')])
    pdf.setFillColor(HexColor('#ded5c3'))
    pdf.rect(0,0,1.3,176,fill=1,stroke=0)
    title = plan['cover_title']
    size = min(10, 1000 / max(pdf.stringWidth(title, 'BookFont', 10), 1))
    pdf.setFont('BookFont', size)
    pdf.setFillColor(HexColor('#444b40'))
    pdf.drawCentredString(67, 34-size*.35, title)
    pdf.restoreState()
    return (17*w/132,19*h/176,100*w/132,100*h/176)
