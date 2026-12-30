"""Read only the bundled, nonsecret connection guide. No runtime/config lookup."""
import hashlib
import json
import re
from pathlib import Path

from .draft_protocol import obj
from . import draft_store as ds

GUIDE_PATH = Path(__file__).resolve().parents[1] / 'CONNECT_AI.md'
ENGLISH_GUIDE_PATH = GUIDE_PATH.with_name('CONNECT_AI.en.md')
RAW_LIMIT = 128 * 1024
TEXT_LIMIT = 64 * 1024
UTF8_LIMIT = 80 * 1024
SECTIONS = ('capability', 'connection-summary', 'local', 'tunnel', 'https',
            'verification', 'recovery', 'source-setup', 'assisting')
PARENTS = {name: 'index' for name in (*SECTIONS, 'roles', 'handoff')}
PARENTS.update({'index': None, 'local/registration': 'local', 'https/serve': 'https',
                'https/credentials': 'https', 'recovery/stale': 'recovery',
                'recovery/transport': 'recovery', 'handoff/new-chat': 'handoff'})
DESCRIPTION = '非秘密の接続案内。まず section="index" で見出しを読み、必要なsectionだけ取得します。権限や接続成功の証明ではありません。'
UNAVAILABLE = 'Connection guide unavailable; check the installed Core files.'
SUMMARY_UNAVAILABLE = '接続ガイドは取得できません。接続設定は進めず、Coreの同梱ファイルを確認してください。'
ERROR = dict(ok=False, error=dict(code='CONNECTION_GUIDE_UNAVAILABLE', message=UNAVAILABLE))
OUTPUT = dict(type='object', oneOf=[
    obj(dict(ok=dict(const=True), guideVersion=dict(const=1),
             edition=dict(const='core-connection-guide-v1'), source=dict(const='CONNECT_AI.md'),
             contentDigest=dict(type='string', pattern='^[a-f0-9]{64}$'),
             text=dict(type='string', maxLength=TEXT_LIMIT),
             currentness=dict(const='installed-file-read'))),
    obj(dict(ok=dict(const=False), error=obj(dict(
        code=dict(const='CONNECTION_GUIDE_UNAVAILABLE'), message=dict(const=UNAVAILABLE)))))
])
HASH = dict(type='string', pattern='^[a-f0-9]{64}$')
INPUT = dict(type='object', oneOf=[obj({}), obj(dict(
    section=dict(type='string', minLength=1, maxLength=80), expectedContentDigest=HASH), ['section'])])
for variant in INPUT['oneOf']:variant['properties']['textFormat']=dict(enum=['json','readable'])
for variant in INPUT['oneOf']:
    meanings=dict(section='Section id from index.children; omit all arguments for index.',expectedContentDigest='Copy index contentDigest; stale means reread index.',textFormat='Optional presentation, default json.')
    for key in variant['properties']:variant['properties'][key]=dict(variant['properties'][key],description=meanings[key])
CHILD = obj({k: dict(type='string') for k in ('id', 'title', 'summary')})
OUTPUT['oneOf'] += [obj(dict(ok=dict(const=True), guideVersion=dict(const=2),
    edition=dict(const='core-connection-guide-v2'), source=dict(enum=['CONNECT_AI.md', 'CONNECT_AI.en.md']),
    currentness=dict(const='installed-file-read'), contentDigest=HASH,
    sectionId=dict(type='string'), parentId=dict(type=['string', 'null']),
    title=dict(type='string'), summary=dict(type='string'), text=dict(type='string', maxLength=TEXT_LIMIT),
    children=dict(type='array', items=CHILD)))]
for code, message in [('STALE', 'Connection guide changed; read index again.'),
                       ('INVALID_INPUT', 'Unknown connection guide section.')]:
    props = dict(ok=dict(const=False), guideVersion=dict(const=2),
                 error=obj(dict(code=dict(const=code), message=dict(const=message))))
    if code == 'STALE': props.update(contentDigest=HASH, nextSection=dict(enum=['index', 'en/index']))
    OUTPUT['oneOf'].append(obj(props))


def arguments(value):
    ds.need(type(value) is dict and set(value) <= {'section', 'expectedContentDigest'}, 'INVALID_INPUT')
    if not value: return value
    ds.need(type(value.get('section')) is str and 0 < len(value['section']) <= 80, 'INVALID_INPUT')
    if 'expectedContentDigest' in value:
        ds.need(type(value['expectedContentDigest']) is str and
                re.fullmatch('[a-f0-9]{64}', value['expectedContentDigest']) is not None, 'INVALID_INPUT')
    return value


def _sections(text):
    start, end = '<!-- kmad-index-data:start -->', '<!-- kmad-index-data:end -->'
    if text.count(start) != 1 or text.count(end) != 1: raise ValueError('index')
    raw = text.split(start)[1].split(end)[0].strip()
    rows = ds.decode(raw.encode('utf-8'))
    if json.dumps(rows, ensure_ascii=False, separators=(',', ':')) != raw: raise ValueError('index encoding')
    if type(rows) is not list or len(rows) != len(PARENTS): raise ValueError('index')
    result, spans = {}, {}
    for row in rows:
        if (type(row) is not dict or set(row) != {'id', 'parentId', 'title', 'summary'} or
                type(row['id']) is not str or row['id'] not in PARENTS or row['id'] in result or
                row['parentId'] != PARENTS[row['id']] or
                any(type(row[k]) is not str or not 0 < len(row[k]) <= 300 for k in ('title', 'summary'))):
            raise ValueError('index')
        name = row['id']; left, right = '<!-- kmad-'+name+':start -->', '<!-- kmad-'+name+':end -->'
        if text.count(left) != 1 or text.count(right) != 1: raise ValueError('section')
        a, b = text.index(left), text.index(right)
        if b <= a: raise ValueError('section')
        result[name] = {**row, 'text': text[a+len(left):b].strip()}
        spans[name] = (a, b+len(right))
    for name, parent in PARENTS.items():
        if parent not in (None, 'index'):
            a, b = spans[name]; pa, pb = spans[parent]
            if not pa < a < b < pb: raise ValueError('nesting')
            # Parent reads never include the child body.
            result[parent]['text'] = result[parent]['text'].replace(text[a:b], '').strip()
    for name, row in result.items():
        if not row['text']: raise ValueError('empty section')
        row['children'] = [dict(id=r['id'], title=r['title'], summary=r['summary'])
                           for r in rows if r['parentId'] == name]
    return result


def _text(guide_path=None):
    with (GUIDE_PATH if guide_path is None else guide_path).open('rb') as stream:
        raw = stream.read(RAW_LIMIT + 1)
    if len(raw) > RAW_LIMIT:
        raise ValueError('guide size')
    text = raw.decode('utf-8').removeprefix('\ufeff').replace('\r\n', '\n')
    if len(text) > TEXT_LIMIT or len(text.encode('utf-8')) > UTF8_LIMIT:
        raise ValueError('guide size')
    previous = -1
    for name in SECTIONS:
        start, end = '<!-- kmad-'+name+':start -->', '<!-- kmad-'+name+':end -->'
        if text.count(start) != 1 or text.count(end) != 1:
            raise ValueError('guide section')
        left, right = text.index(start), text.index(end)
        if left <= previous or right <= left or not text[left+len(start):right].strip():
            raise ValueError('guide section')
        previous = right + len(end)
    return text


_MISSING = object()


def payload(value=_MISSING):
    args = arguments({} if value is _MISSING else value)
    section_id = args.get('section')
    english = section_id is not None and section_id.startswith('en/')
    prefix = 'en/' if english else ''
    guide_path = ENGLISH_GUIDE_PATH if english else GUIDE_PATH
    topic_id = section_id[len(prefix):] if section_id is not None else None
    try:
        text = _text(guide_path)
        sections = _sections(text)
    except (OSError, UnicodeError, ValueError, ds.DraftError):
        return dict(ok=False, error=dict(ERROR['error']))
    digest = hashlib.sha256(text.encode('utf-8')).hexdigest()
    if args:
        if topic_id not in sections:
            return dict(ok=False, guideVersion=2, error=dict(code='INVALID_INPUT', message='Unknown connection guide section.'))
        if args.get('expectedContentDigest', digest) != digest:
            return dict(ok=False, guideVersion=2, error=dict(code='STALE',
                message='Connection guide changed; read index again.'), contentDigest=digest, nextSection=prefix+'index')
        row = sections[topic_id]
        return dict(ok=True, guideVersion=2, edition='core-connection-guide-v2',
            source='CONNECT_AI.en.md' if english else 'CONNECT_AI.md',
            currentness='installed-file-read', contentDigest=digest, sectionId=section_id,
            parentId=prefix+row['parentId'] if row['parentId'] is not None else None,
            title=row['title'], summary=row['summary'], text=row['text'],
            children=[{**child, 'id': prefix+child['id']} for child in row['children']])
    return dict(ok=True, guideVersion=1, edition='core-connection-guide-v1',
                source='CONNECT_AI.md', currentness='installed-file-read',
                contentDigest=digest, text=text)


def summary():
    """Only legacy guide callers degrade; the dedicated reader fails closed."""
    value = payload({'section': 'connection-summary'})
    if not value['ok']:
        return SUMMARY_UNAVAILABLE
    return value['text']
