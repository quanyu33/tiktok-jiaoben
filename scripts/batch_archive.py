"""Only manage files registered by the local collection workflow."""
import re
import subprocess
import time
from pathlib import Path
from datetime import date
import av
from db import get_conn, BASE_DIR
from gallery import select_batch

MEDIA=BASE_DIR/'data/videos'
WEB=MEDIA/'web'
PERIOD=72*3600

def ledger():
    c=get_conn()
    c.execute("""CREATE TABLE IF NOT EXISTS media_retention(
        video_id TEXT PRIMARY KEY REFERENCES videos(video_id),
        keep INTEGER NOT NULL, ready REAL NOT NULL, done INTEGER DEFAULT 0,
        size INTEGER NOT NULL, stamp INTEGER NOT NULL)""")
    return c

def info(path):
    with av.open(str(path)) as f:
        v=f.streams.video[0]
        return v.name,v.width,v.height,f.duration/1e6,bool(f.streams.audio)

def verify(src,dst):
    _,w,h,d,a=info(src)
    codec,x,y,t,b=info(dst)
    if codec!='h264' or y<min(h,960)-1 or x<min(w,round(w*960/h))-2 or abs(d-t)>.5 or (a and not b):
        raise ValueError('Invalid playback copy '+dst.name)
    subprocess.run(['ffmpeg','-nostdin','-v','error','-xerror','-i',str(dst),'-f','null','-'],check=True)

def playback(src):
    WEB.mkdir(exist_ok=True)
    if WEB.resolve()!=WEB.absolute() or MEDIA.resolve()!=MEDIA.absolute():
        raise ValueError('Unexpected media directory')
    dst=WEB/src.name
    if dst.exists():
        return dst
    tmp=dst.with_suffix('.building.mp4')
    for args in (['h264_nvenc','-preset','p2','-cq','23'],['libx264','-preset','veryfast','-crf','23','-threads','4']):
        cmd=['ffmpeg','-nostdin','-v','error','-y','-i',str(src),'-vf',r'scale=-2:min(960\,ih),format=yuv420p','-c:v',*args,'-c:a','aac','-movflags','+faststart',str(tmp)]
        if subprocess.run(cmd).returncode==0:
            verify(src,tmp)
            tmp.rename(dst)
            return dst
    raise RuntimeError('Transcode failed '+src.name)

def register(batch):
    date.fromisoformat(batch)
    _,_,items=select_batch(batch)
    picks={item['id'] for item in items}
    c=ledger()
    now=time.time()
    for r in c.execute("""SELECT * FROM videos WHERE first_seen_date=? AND region='US'
       AND status IN ('transcribed','skipped_no_speech','analyzed') AND is_compressed=0""",(batch,)).fetchall():
        vid=r['video_id']
        src=Path(r['local_video_path'] or '')
        if not vid.isdigit() or src!=MEDIA/(vid+'.mp4') or not src.is_file() or src.resolve()!=src:
            continue
        keep=vid in picks or r['status']=='analyzed'
        if keep:
            playback(src)
        st=src.stat()
        with c:
            c.execute("""INSERT INTO media_retention(video_id,keep,ready,size,stamp) VALUES(?,?,?,?,?)
                ON CONFLICT(video_id) DO UPDATE SET keep=max(keep,excluded.keep)""",
                (vid,int(keep),now+PERIOD,st.st_size,st.st_mtime_ns))
    c.close()
    return len(picks)

def update_report(batch,vid,keep):
    date.fromisoformat(batch)
    report=BASE_DIR.parent/f'US-{batch}.html'
    if not report.is_file() or report.is_symlink():return
    html=report.read_text(encoding='utf8')
    link=f'tiktok-jiaoben/data/videos/{vid}.mp4'
    if link not in html:return
    if keep:
        html=html.replace(link,link.replace('videos/','videos/web/'))
    else:
        html=re.sub(r'<a [^>]*href="'+re.escape(link)+r'">[^<]*</a>','本地副本已清理',html)
    if link in html: raise ValueError('Unresolved link')
    tmp=report.with_suffix('.html.new')
    tmp.write_text(html,encoding='utf8')
    tmp.replace(report)

def check_and_run_batch_archive():
    c=ledger()
    result={'retained':0,'cleared':0,'errors':[]}
    rows=c.execute("""SELECT m.*,v.status,v.local_video_path,v.first_seen_date,
        EXISTS(SELECT 1 FROM video_analyses a WHERE a.video_id=m.video_id) analyzed
        FROM media_retention m JOIN videos v USING(video_id)
        WHERE done=0 AND ready<=?""",(time.time(),)).fetchall()
    for r in rows:
        vid=r['video_id']
        if not vid.isdigit():continue
        src=MEDIA/(vid+'.mp4')
        dst=WEB/src.name
        cover=src.with_suffix('.jpg')
        try:
            if any(p.resolve()!=p for p in (src,dst,cover)):raise ValueError('Unexpected path')
            st=src.stat()
            if (st.st_size,st.st_mtime_ns)!=(r['size'],r['stamp']):raise ValueError('Source changed')
            keep=bool(r['keep'] or r['analyzed'] or r['status']=='analyzed')
            if Path(r['local_video_path'] or '')!=src:raise ValueError('Path changed')
            if keep: verify(src,playback(src))
            update_report(r['first_seen_date'],vid,keep)
            with c:
                c.execute("UPDATE videos SET local_video_path=?,is_compressed=?,archive_name=? WHERE video_id=?",
                    (str(dst) if keep else None,int(keep),dst.stem if keep else None,vid))
                c.execute("UPDATE media_retention SET done=1 WHERE video_id=?",(vid,))
            if not keep:
                dst.unlink(missing_ok=True)
                cover.unlink(missing_ok=True)
            src.unlink()
            result['retained' if keep else 'cleared']+=1
        except Exception as exc:
            result['errors'].append((vid,str(exc)))
    c.close()
    return result

if __name__=='__main__':
    print(check_and_run_batch_archive())
