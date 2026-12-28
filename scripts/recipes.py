"""Reusable Chinese recipes. Raw transcripts never become card titles or examples."""
import json
import re
import unicodedata
from pathlib import Path

GROUPS = {
    'H': ('hook', '一、前 3 秒开头', 'hookType'),
    'S': ('selling', '二、卖点呈现', 'selling'),
    'R': ('rhythm', '三、情绪节奏', 'rhythm'),
    'C': ('cta', '四、收尾引导', 'cta'),
}
# Priority matters for compound labels, e.g. a question about an unexpected use.
ORDER = {
    'H': [12, 14, 10, 11, 8, 7, 4, 3, 6, 2, 1, 13, 15, 5, 19, 16, 17, 9, 18],
    'S': [3, 4, 2, 9, 6, 8, 7, 5, 1, 10],
    'R': [3, 5, 6, 4, 2, 7, 1],
    'C': [8, 7, 9, 4, 5, 2, 3, 1, 6, 10],
}


def validate_recipes(entries):
    if not isinstance(entries, dict) or not entries.keys() <= GROUPS.keys():
        raise ValueError('配方环节须为 H、S、R、C')
    for spec in entries.values():
        if not isinstance(spec, dict) or set(spec) != {'name', 'example', 'tip'}:
            raise ValueError('新配方须包含类型名、中文示例和拍法')
        for key, limit in [('name', 24), ('example', 90), ('tip', 70)]:
            value = spec[key]
            if (not isinstance(value, str) or len(value)>limit or
                    not re.search('[一-鿿]', value) or re.search('[A-Za-z<>]', value)):
                raise ValueError('配方请用精简中文归纳，勿粘贴原文 '+key)


def store_recipes(db, vid, entries):
    validate_recipes(entries)
    if not entries:
        return
    db.execute('CREATE TABLE IF NOT EXISTS recipe_reviews(video_id TEXT PRIMARY KEY, specs TEXT NOT NULL)')
    db.execute('INSERT OR REPLACE INTO recipe_reviews VALUES (?,?)',
               (vid, json.dumps(entries, ensure_ascii=False)))


def read_recipes(db):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='recipe_reviews'").fetchone():
        return {}
    return {vid: json.loads(data) for vid, data in db.execute('SELECT video_id,specs FROM recipe_reviews')}


def token(name):
    return re.sub(r'[\W_]+', '', unicodedata.normalize('NFKC', name))


def build(rows):
    groups = {k: dict(key=key, title=title, items=[]) for k,(key,title,_) in GROUPS.items()}
    index, rules, names = {}, {}, {}
    for line in Path(__file__).with_name('recipes.txt').read_text(encoding='utf-8-sig').splitlines():
        code, name, example, tip, *patterns = line.split('|')
        k = code[0]
        spec = dict(name=name, example=example, tip=tip)
        validate_recipes({k: spec})
        index[code] = dict(code=code, classic=int(code[1:])<=dict(H=9,S=6,R=5,C=6)[k], **spec)
        rules[code] = patterns
        names[k,token(name)] = code
        groups[k]['items'].append(index[code])
    for v in sorted(rows, key=lambda x: (x['batchDate'],x['id'])):
        reviews = v.get('recipes', {})
        validate_recipes(reviews)
        for k, (key, _, field) in GROUPS.items():
            text = v[field].lower()
            if k == 'C':
                if '配音截断' in v['rhythm'] or ('揭晓' in v['rhythm'] and 'my name is' in text):
                    text = '画面收尾'
                elif 'fabric scissors' in text and 'paper' in text:
                    text = '核对适用材料'
            spec = reviews.get(k)
            if spec:
                identity = (k,token(spec['name']))
                if identity not in names:
                    code = k + str(len(groups[k]['items'])+1)
                    names[identity] = code
                    groups[k]['items'].append(dict(code=code,classic=False,**spec))
                code = names[identity]
            else:
                code = names.get((k,token(text)))
                if not code:
                    code = next((c for num in ORDER[k] for c in [k+str(num)]
                                 if any(word in text for word in rules[c])), '')
            v[k.lower()+'Code'] = code
    return list(groups.values())
