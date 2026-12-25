from pathlib import Path
from db import get_conn
import json
from difflib import SequenceMatcher

def eligible(sold, plays):
    return (sold or 0)>500 and (plays or 0)>100000

def opening(path):
    import av
    import numpy as np
    frames=[]
    with av.open(str(path)) as f:
        f.streams.video[0].thread_count=2
        for frame in f.decode(video=0):
            if frame.time is not None and frame.time>=.1+len(frames)*.55:
                frames.append(np.asarray(frame.to_image().resize((16,24)),dtype=np.int16))
                if len(frames)==6:break
    return frames

def duplicate(a,b,cache):
    import numpy as np
    left,right=[(x['txt'] or '').lower().split() for x in (a,b)]
    if SequenceMatcher(None,left,right,autojunk=False).ratio()<.78:return False
    for x in (a,b):
        if x['id'] not in cache:cache[x['id']]=opening(Path(__file__).resolve().parent.parent/x['src'])
    f,g=cache[a['id']],cache[b['id']]
    if min(len(f),len(g))<3:return False
    return sum(np.abs(i-j).mean()<17 for i,j in zip(f,g))>=.8*max(len(f),len(g))

def select_batch(date=None):
    c=get_conn()
    date=date or c.execute("select max(first_seen_date) from videos where region='US'").fetchone()[0]
    rows=c.execute("""select v.video_id id,v.product_id pid,v.is_ad ad,v.category_name cat,v.video_desc caption,v.raw_transcript txt,v.tiktok_url url,v.local_video_path path,v.units_sold sold,v.play_count plays,v.duration dur,p.title title from videos v left join products p using(product_id) where v.region='US' and v.first_seen_date=? order by v.units_sold desc""",(date,)).fetchall()
    c.close()
    root=Path(__file__).resolve().parent.parent
    review=json.loads(Path(__file__).with_name("picks.json").read_text(encoding="utf8")).get(date)
    items=[]
    cache={}
    for row in rows:
        r=dict(row)
        p=Path(r.pop('path') or '')
        if not eligible(r['sold'],r['plays']) or p.suffix.lower()!='.mp4':
            continue
        if review is not None and review.get(r['id'], '') is None:
            continue
        if sum(x['pid']==r['pid'] for x in items)>=5:
            continue
        r['why']=(review or {}).get(r['id'],'')
        r.update(src='',cover='',kind='原链接')
        if p.is_file() and p.resolve().is_relative_to(root):
            web=root/'data/videos/web'/p.name
            r['src']=(web if web.is_file() else p).relative_to(root).as_posix()
            r['kind']='音频' if p.suffix in ('.m4a','.mp3') else '视频'
            if r['kind']=='视频':
                poster=root/'data/videos'/p.with_suffix('.jpg').name
                if not poster.exists():
                    import av
                    with av.open(str(p)) as probe:
                        if not probe.streams.video:continue
                    import av
                    with av.open(str(p)) as f:
                        f.seek(min(1400000,(f.duration or 0)//4))
                        frame=next(f.decode(video=0)).to_image()
                        frame.thumbnail((430,650))
                        frame.save(poster,quality=85)
                r['cover']=poster.relative_to(root).as_posix()
        if not r['cover']:continue
        if not (r['url'] or '').startswith('https://www.tiktok.com/'):r['url']=''
        if not r['why'] and any(duplicate(r,x,cache) for x in items if x['pid']==r['pid']):
            continue
        items.append(r)
    items.sort(key=lambda x:not x['cover'])
    return date,len(rows),items

def sync_public_details(local_html):
    """Update only approved text fields for the current public selection."""
    snapshot = Path(__file__).with_name('featured.json')
    data = json.loads(snapshot.read_text(encoding='utf8'))
    html = Path(local_html).read_text(encoding='utf8')
    rows, _ = json.JSONDecoder().raw_decode(html.split('const rows=', 1)[1])
    by_id = {r['id']: r for r in rows}
    if len(by_id) != len(rows) or set(by_id) != {v['id'] for v in data['items']}:
        raise ValueError('Match the public selection and the local batch before exporting')
    for v in data['items']:
        source = by_id[v['id']]
        for key in ('title', 'txt', 'caption'):
            v[key] = source[key] or ''
    if 'previous' in data:
        prior, _ = json.JSONDecoder().raw_decode(html.split('const previousBatch=', 1)[1])
        if not prior or prior['date'] != data['previous']['date']:
            raise ValueError('Previous batch dates do not match')
        prior_rows = {r['id']: r for r in prior['items']}
        if set(prior_rows) != {v['id'] for v in data['previous']['items']}:
            raise ValueError('Previous batch selections do not match')
        for video in data['previous']['items']:
            for key in ('title', 'txt', 'caption'):
                video[key] = prior_rows[video['id']][key] or ''
    snapshot.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf8')


def previous_local_batch(batch):
    reviews = json.loads(Path(__file__).with_name("picks.json").read_text(encoding="utf8"))
    if batch in reviews:
        _, total, videos = select_batch(batch)
        if videos:
            return dict(date=batch, count=total, items=videos)


def gallery(public=False):
    date,count,items=(None,0,[]) if public else select_batch()
    use_snapshot = public or not items
    if use_snapshot:
        published=json.loads(Path(__file__).with_name('featured.json').read_text(encoding='utf8'))
        if any(not {'title','txt','caption'}.issubset(item) for item in published['items']):
            raise ValueError('Missing public card details. Run --public --details-from with the matching local HTML.')
        date,count,items=published['date'],published['count'],published['items']
    review=json.loads(Path(__file__).with_name("picks.json").read_text(encoding="utf8")).get(date)
    template=Path(__file__).with_name('gallery.html').read_text(encoding='utf8')
    previous = None
    if date:
        from datetime import date as day, timedelta
        yesterday = (day.fromisoformat(date) - timedelta(days=1)).isoformat()
        if use_snapshot:
            candidate = published.get('previous')
            if candidate and candidate['date'] == yesterday:
                previous = candidate
        else:
            previous = previous_local_batch(yesterday)
    template = template.replace('PREVIOUS_JSON', json.dumps(previous, ensure_ascii=False).replace('<', r'\u003c'))
    return len(items),template.replace('PICK_STATUS','开头画面已复核' if review is not None else '自动初筛').replace('TOTAL_ROWS',str(count)).replace('PICK_ROWS',str(len(items))).replace('BATCH_DATE',date or '').replace('ITEM_JSON',json.dumps(items,ensure_ascii=False).replace('<',r'\u003c'))
