"""Review queue and transactional import for one US ranking date. No network calls.

拆解时先对照 recipes.txt，已有手法复用，仅在发现新机制时填写 recipes。
例如 {"H":{"name":"闭眼盲测","example":"闭眼猜猜哪边是旧的？","tip":"揭晓时再转身。"}}
H/S/R/C 分别对应开头、卖点、节奏、收尾。同名复用，商品、颜色和台词变化不单列。
"""
import json
import sys
from pathlib import Path
from datetime import datetime, timezone, date
from db import BASE_DIR, get_conn
from gallery import select_batch
from recipes import store_recipes

FIELDS = ('attr','reason','hookType','hook','pain','selling','cta','rhythm','visual','formula')
COLUMNS = ('attribution','attribution_reason','hook_type','hook_content','core_pain_point',
           'selling_point_presentation','cta_phrase','emotion_rhythm','visual_summary','reusable_structure')


def validate(item):
    missing = [k for k in ('zh', *FIELDS) if not isinstance(item.get(k), str) or not item[k].strip()]
    if missing or item.get('attr') not in ('script_driven','visual_driven','balanced'):
        raise ValueError(f"Incomplete script {item.get('id')}: {missing or 'attr'}")


def verify_gallery(html, scripts):
    """Block a partial dashboard even when the daily runner is bypassed."""
    decoder = json.JSONDecoder()
    current, _ = decoder.raw_decode(html.split("const rows=", 1)[1])
    previous, _ = decoder.raw_decode(html.split("const previousBatch=", 1)[1])
    indexed = {v["id"]: v for v in scripts}
    missing = []
    for v in current + (previous["items"] if previous else []):
        row = indexed.get(v["id"])
        if not row or row["en"] != (v["txt"] or ""):
            missing.append(v["id"])
            continue
        validate(row)
    if missing:
        raise ValueError(f"精选与脚本库不一致，缺少或转写有差异的 ID: {missing}")


def finish(batch, source=None):
    date.fromisoformat(batch)
    _, _, items = select_batch(batch)
    wanted = {r['id']: r for r in items}
    folder = BASE_DIR / 'data' / 'analysis'
    folder.mkdir(parents=True, exist_ok=True)
    queue = folder / (batch+'.pending.json')
    source = Path(source) if source else folder / (batch+'.json')
    db = get_conn()
    try:
        def missing():
            found = db.execute("""SELECT v.video_id, v.raw_transcript_zh, """ +
                ','.join('a.'+k for k in COLUMNS) + """
                FROM videos v JOIN video_analyses a USING(video_id)
                WHERE v.first_seen_date=? AND v.status='analyzed'""",(batch,))
            return wanted.keys() - {r[0] for r in found if all((x or '').strip() for x in r[1:])}

        todo = missing()
        if todo and not source.exists():
            queue.write_text(json.dumps([dict(r, recipes={}, **dict.fromkeys(('zh', *FIELDS), ''))
                for r in items if r['id'] in todo],ensure_ascii=False,indent=2),encoding='utf8')
            raise SystemExit(f'{batch} 尚未完成，{len(todo)} 条精选待拆解。填写 {queue} 后另存为 {source.name}，运行 python scripts/script_batch.py {batch}，无需重新采集。')
        if todo:
            reviews = json.loads(source.read_text(encoding='utf-8-sig'))
            by_id = {r['id']:r for r in reviews}
            if len(by_id)!=len(reviews) or not todo.issubset(by_id) or not by_id.keys() <= wanted.keys():
                raise ValueError(f'{batch} review IDs do not match selected videos')
            now = datetime.now(timezone.utc).isoformat()
            with db:
                for vid in sorted(todo):
                    r = by_id[vid]
                    validate(r)
                    store_recipes(db, vid, r.get("recipes", {}))
                    db.execute("""INSERT OR REPLACE INTO video_analyses
                        (video_id,attribution,attribution_reason,hook_type,hook_content,core_pain_point,
                         selling_point_presentation,cta_phrase,emotion_rhythm,visual_summary,reusable_structure,analyzed_at)
                        VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""", (vid, *(r[k] for k in FIELDS), now))
                    db.execute("""UPDATE videos SET raw_transcript_zh=?,status='analyzed',last_updated_at=?
                                  WHERE video_id=? AND first_seen_date=?""",(r['zh'],now,vid,batch))
                if missing():
                    raise ValueError('Script coverage check failed')
        print(f'{batch} 已核验脚本 {len(items)}/{len(items)}')
    finally:
        db.close()


if __name__=='__main__':
    from batch_archive import register
    from rebuild_dashboard import rebuild_dashboard
    for batch in sys.argv[1:]:
        register(batch)
        finish(batch)
    rebuild_dashboard()
