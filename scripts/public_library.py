"""Publish only reviewed script fields. Never copy databases or media."""
import json
from recipes import validate_recipes
from pathlib import Path

ROOT = Path(__file__).parent
LIBRARY = ROOT / 'library.json'
FIELDS = ('id cat dup title sales plays dur attr url batchDate seenDate entered hook hookType '
          'reason pain selling cta rhythm visual formula zh en hCode sCode rCode cCode').split()


def selected():
    picks = json.loads((ROOT/'picks.json').read_text(encoding='utf8'))
    return {vid: day for day, batch in picks.items() for vid, note in batch.items() if note}


def sync_library(html_path):
    html = html_path.read_text(encoding='utf8')
    rows, _ = json.JSONDecoder().raw_decode(html.split('const VIDEOS = ', 1)[1])
    approved = selected()
    scripts = [dict({k: r[k] for k in FIELDS}, **({'recipes':r['recipes']} if r.get('recipes') else {})) for r in rows if r['id'] in approved]
    validate(scripts, approved)
    LIBRARY.write_text(json.dumps(scripts, ensure_ascii=False, indent=2)+'\n', encoding='utf8')


def validate(rows, approved):
    if len(rows) != len(approved) or {r['id']:r['seenDate'] for r in rows} != approved:
        raise ValueError('Selected video IDs or ranking dates differ from script library')
    for r in rows:
        validate_recipes(r.get('recipes', {}))
        if set(r) - {'recipes'} != set(FIELDS) or not r['id'].isdigit():
            raise ValueError('Unexpected script fields or invalid ID')
        if not all(r[k] for k in 'zh hookType hook reason pain selling cta rhythm visual formula'.split()):
            raise ValueError('Missing script analysis: '+r['id'])
        if r['url'] and not r['url'].startswith('https://www.tiktok.com/'):
            raise ValueError('Unexpected video URL')


def merge_library(existing, public=True):
    approved = selected()
    scripts = json.loads(LIBRARY.read_text(encoding='utf8'))
    if public:
        validate(scripts, approved)
    featured = json.loads((ROOT/'featured.json').read_text(encoding='utf8'))
    for batch in (featured, featured.get('previous')):
        if public and batch and any(approved.get(v['id']) != batch['date'] for v in batch['items']):
            raise ValueError('Featured videos missing from approved scripts')
    merged = {r['id']:r for r in existing}
    for row in scripts:
        if public or row['id'] not in merged:
            merged[row['id']] = dict(row, archive='本地管理')
    return sorted(merged.values(), key=lambda r: -r['sales'])
