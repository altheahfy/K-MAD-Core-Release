"""Finite operations on an immutable v5 proposal. All edits affect a private copy."""
import copy
import json

from .plan_governance import digest
from .project_plan_structure import BASE, HISTORICAL
from .project_plan_validation import require, exact

PREVIEW = 'plan_delta_preview'
SAVE = 'plan_delta_save'
NODES = BASE
SHAPES = {
    'replaceTextOnce': 'field old new',
    'replaceNode': 'collection id beforeDigest value',
    'removeNode': 'collection id beforeDigest',
    'insertNodeAfter': 'collection afterId value',
    'insertSourceAfter': 'afterRef ref',
    'removeSource': 'ref',
}


def size(value):
    return len(json.dumps(value, separators=(',', ':'), ensure_ascii=False, allow_nan=False).encode('utf-8'))


def check(ok, path, condition):
    require(ok, path, condition, 'valid bounded Plan delta')


def position(items, key, target, path):
    matches = [i for i, item in enumerate(items) if (item[key] if key else item) == target]
    check(len(matches) == 1, path, 'priorValueMismatch')
    return matches[0]


def selected(payload, selector):
    exact(selector,('collection','id'),'/node')
    name,ident=selector['collection'],selector['id'];graph=payload['structure']
    check(type(name) is str and type(ident) is str,'/node','shape')
    if graph.get('contractVersion')!=5 and name=='domains':
        check(ident in graph.get('domains',{}),'/node','domain');return graph['domains'][ident]
    check(name in (NODES if graph.get('contractVersion')==5 else HISTORICAL),'/node','collection')
    items=graph.get(name,[])
    return items[position(items,'acId' if name=='acceptanceLinks' else 'id',ident,'/node')]


def reconstruct(base, packet, save, validate_ref):
    keys = ['version', 'baseRef', 'basePayloadDigest', 'ops']
    exact(packet, keys + (['resultPayloadDigest'] if save else []), '/payload')
    check(type(packet['version']) is int and packet['version'] == 2 and
          base['structure']['contractVersion'] == 5, '/payload', 'version')
    check(packet['basePayloadDigest'] == digest(base), '/payload', 'baseMismatch')
    ops = packet['ops']
    check(type(ops) is list and 1 <= len(ops) <= 32, '/payload/ops', 'limit')
    result = copy.deepcopy(base)
    targets, anchors, removed = set(), set(), set()
    edits = {}
    summary = []
    for i, op in enumerate(ops):
        path = '/payload/ops/' + str(i)
        check(type(op) is dict and isinstance(op.get('op'), str) and op['op'] in SHAPES, path, 'unknownOperation')
        kind = op['op']
        exact(op, ['op', *SHAPES[kind].split()], path)
        check(size(op) <= 8192, path, 'limit')
        if kind == 'replaceTextOnce':
            field, old, new = op['field'], op['old'], op['new']
            check(field in ('plan','acceptanceCriteria','testPlan') and isinstance(old,str) and old and
                  isinstance(new,str) and old != new, path, 'shape')
            source = base[field]
            start = source.find(old)
            check(start >= 0 and source.find(old,start+1) < 0, path, 'ambiguousText')
            end = start + len(old)
            spans = edits.setdefault(field, [])
            check(all(end <= a or start >= b for a,b,_ in spans), path, 'duplicateTarget')
            at = start + sum(change for _,b,change in spans if b <= start)
            current = result[field]
            check(current.find(old) == at and current.find(old,at+1) < 0, path, 'ambiguousText')
            result[field] = current[:at] + new + current[at+len(old):]
            spans.append((start,end,len(new)-len(old)))
            summary.append(dict(field=field, position=at, beforeDigest=digest(old), afterDigest=digest(new),
                                beforeLength=len(old), afterLength=len(new), before=old[:80], after=new[:80]))
            continue
        insert = kind.startswith('insert')
        remove = kind.startswith('remove')
        if 'Source' in kind:
            name, key, ident, anchor = 'sourceRefs', None, op['ref'], op.get('afterRef')
            validate_ref(ident)
            check(ident['kind'] in ('observation','proposal'),path,'referenceKind')
            original, items = base.get(name,[]), result.setdefault(name,[])
            value = ident
        else:
            name = op['collection']
            check(name in NODES, path, 'collection')
            original, items = base['structure'][name], result['structure'][name]
            key = 'id'
            value = op.get('value')
            ident = value.get(key) if insert and isinstance(value,dict) else op.get(key)
            check(isinstance(ident,str) and (remove or isinstance(value,dict) and value.get(key)==ident),path,'identity')
            anchor = op.get('afterId')
        target = (name,digest(ident))
        check(target not in targets,path,'duplicateTarget')
        targets.add(target)
        if insert:
            check(all((x[key] if key else x)!=ident for x in original),path,'duplicateTarget')
            mark = (name,digest(anchor))
            check(mark not in anchors and mark not in removed,path,'anchorConflict')
            anchors.add(mark)
            if anchor is not None:
                position(original,key,anchor,path)
            at = 0 if anchor is None else position(items,key,anchor,path)+1
            items.insert(at,value)
            old = None
        else:
            old = original[position(original,key,ident,path)]
            if key:
                check(digest(old)==op['beforeDigest'],path,'priorValueMismatch')
            at = position(items,key,ident,path)
            if remove:
                check(target not in anchors,path,'anchorConflict')
                removed.add(target)
                items.pop(at)
            else:
                items[at] = value
        summary.append(dict(collection=name, target=ident, position=at, beforeDigest=digest(old) if old is not None else None,
                            afterDigest=None if remove else digest(value)))
    from .project_plan_validation import WRITE_LIMIT
    check(size(result) <= WRITE_LIMIT, '/payload', 'limit')
    result_digest = digest(result)
    if save:
        check(packet['resultPayloadDigest']==result_digest,'/payload/resultPayloadDigest','resultMismatch')
    return result, dict(basePayloadDigest=packet['basePayloadDigest'], resultPayloadDigest=result_digest, changes=summary)
