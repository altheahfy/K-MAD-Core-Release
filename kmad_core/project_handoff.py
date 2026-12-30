"""Project-scoped coordination, never canonical approval or an agent launcher.

Caller holds auth -> session -> document locks. This owner takes the final
storage lock, publishes immutable events, and keeps no secondary receipt/index.
"""
import copy
import hashlib
import heapq
import os
import re
import uuid

from . import draft_store as ds
from .project_document import locked, holds_lock, safe_path, check_handle, publish
from .project_participants import ROLES
from .project_revision import now, hexhash
from .project_runtime_paths import RuntimePaths
from .project_target_binding import root_identity

REQUEST_LIMIT = 2 * 1024 * 1024
PAYLOAD_LIMIT = 1024 * 1024
PAGE_LIMIT = 256 * 1024
EVENT_LIMIT = 4096
OPERATIONS = frozenset(('handoff_list', 'handoff_read', 'handoff_publish'))
STATUSES = ('READY', 'CLAIMED', 'COMPLETE', 'BLOCKED', 'ACKNOWLEDGED')
TYPES = ('information', 'request', 'instruction', 'result', 'decision')
IDENTITY = ('installationId', 'documentId', 'workspaceId', 'projectId', 'sharingId')
BINDING_MESSAGE = '共有履歴の識別情報がこのProjectまたは選択した共有領域と一致しません。'
TASK_NAME = re.compile(r'([1-9][0-9]*)-([0-9a-f-]{36})\Z')
EVENT_NAME = re.compile(r'([0-9]{10})-([0-9a-f-]{36})\.json\Z')


def decimal(value, minimum=0):
    ds.need(type(value) is str and re.fullmatch(r'0|[1-9][0-9]*', value) is not None)
    ds.need(len(value) <= 100 and int(value) >= minimum)
    return int(value)


def participant(value, writer=False):
    ds.exact(value, ('installationId', 'participantId', 'role') +
             (('authorizationRevision', 'credentialRevision') if writer else ()))
    ds.uid(value['installationId']); ds.uid(value['participantId'])
    ds.need(value['role'] in ROLES)
    if writer:
        ds.integer(value['authorizationRevision']); ds.integer(value['credentialRevision'])


def principal(connection):
    return {k: v for k, v in connection.provenance().items()
            if k in ('installationId', 'participantId', 'role')}


def payload(value):
    ds.exact(value, ('title', 'body', 'outcomeRef', 'artifactRefs', 'documents'))
    ds.need(type(value['title']) is str and 1 <= len(value['title']) <= 200)
    ds.need(type(value['body']) is str)
    ds.need(value['outcomeRef'] is None or type(value['outcomeRef']) is str)
    ds.need(type(value['artifactRefs']) is list and len(value['artifactRefs']) <= 32)
    for ref in value['artifactRefs']:
        ds.exact(ref, ('label', 'uri'))
        ds.need(type(ref['label']) is str and type(ref['uri']) is str and
                0 < len(ref['uri']) <= 2048 and ref['uri'].startswith(('https://', 'kmad-handoff:')))
    ds.need(type(value['documents']) is list and len(value['documents']) <= 8)
    for doc in value['documents']:
        ds.exact(doc, ('name', 'mediaType', 'text'))
        ds.need(type(doc['name']) is str and type(doc['text']) is str and
                doc['mediaType'] in ('text/plain', 'text/markdown', 'application/json'))
    ds.need(len(ds.encode(value)) <= PAYLOAD_LIMIT, 'SIZE_LIMIT')


def reference(value, short=False):
    ds.exact(value, ('eventId', 'revision', 'sha256') if short else
             ('sharingId', 'taskId', 'creationKey', 'eventId', 'revision', 'sha256'))
    ds.uid(value['eventId']); ds.integer(value['revision']); hexhash(value['sha256'])
    ds.need(value['revision'] <= EVENT_LIMIT)
    if not short:
        ds.uid(value['sharingId']); ds.uid(value['taskId']); decimal(value['creationKey'], 1)


def validate_input(op, args):
    ds.need(len(ds.encode(args)) <= REQUEST_LIMIT, 'SIZE_LIMIT')
    if op == 'handoff_publish':
        ds.uid(args['taskId']); ds.uid(args['operationId'])
        ds.need(args['status'] in STATUSES and args['type'] in TYPES)
        if 'fileInput' not in args:payload(args['payload'])
        if args['expectedParent'] is None:
            ds.need('toParticipantId' in args); ds.uid(args['toParticipantId'])
            ds.need(args['status'] == 'READY', 'HANDOFF_TRANSITION_DENIED')
        else:
            reference(args['expectedParent']); ds.need('toParticipantId' not in args)
            ds.need(args['expectedParent']['taskId'] == args['taskId'])
    elif op == 'handoff_read':
        ds.uid(args['taskId']); s = args['selector']
        ds.need(type(s) is dict and s.get('kind') in ('head', 'event', 'operation'))
        ds.exact(s, ('kind',) + (() if s['kind'] == 'head' else
                                 ('eventRef',) if s['kind'] == 'event' else ('operationId',)))
        if s['kind'] == 'event':
            reference(s['eventRef']); ds.need(s['eventRef']['taskId'] == args['taskId'])
        if s['kind'] == 'operation': ds.uid(s['operationId'])
    else:
        f = args.get('filter', {})
        ds.need(type(f) is dict and set(f) <= {'toParticipantId', 'status'})
        if 'toParticipantId' in f: ds.uid(f['toParticipantId'])
        if 'status' in f: ds.need(f['status'] in STATUSES)
        ds.need(args.get('order', 'desc') in ('asc', 'desc'))
        ds.need(type(args.get('limit', 20)) is int and 1 <= args.get('limit', 20) <= 50)
        if 'participantAfterId' in args: ds.uid(args['participantAfterId'])
        c = args.get('cursor')
        if c is not None:
            ds.need(type(c) is dict and c.get('order') in ('asc', 'desc'))
            ds.exact(c, ('sharingId', 'filter', 'order', 'upperKey') +
                     (('afterKey',) if c['order'] == 'asc' else ('beforeKey', 'lowerKey')))
            ds.uid(c['sharingId']); ds.need(c['filter'] == f and 'afterKey' not in args)
            ds.need('order' not in args or args['order'] == c['order'])
            upper = decimal(c['upperKey'])
            if c['order'] == 'asc': ds.need(decimal(c['afterKey']) <= upper)
            else: ds.need(decimal(c['lowerKey']) == 0 < decimal(c['beforeKey']) <= upper + 1)
        elif 'afterKey' in args:
            ds.need(args.get('order') == 'asc'); decimal(args['afterKey'])


def validate_binding(v):
    if v.get('schemaVersion')==2:
        ds.exact(v,('kind','schemaVersion',*IDENTITY,'readOnly'))
        ds.need(v['kind']=='kmad-handoff-binding' and type(v['readOnly']) is bool)
        for k in IDENTITY:ds.uid(v[k])
        return
    ds.exact(v, ('kind', 'schemaVersion', *IDENTITY, 'sourceDirectoryIdentity',
                 'sourceFileName', 'storageDirectoryIdentity'))
    ds.need(v['kind'] == 'kmad-handoff-binding'); ds.version(v['schemaVersion'])
    for k in IDENTITY: ds.uid(v[k])
    ds.need(type(v['sourceFileName']) is str and bool(v['sourceFileName']))
    for k in ('sourceDirectoryIdentity', 'storageDirectoryIdentity'):
        ds.exact(v[k], ('volumeId', 'fileId'))
        for x in v[k].values(): ds.text(x, limit=128)


def validate_event(v):
    ds.exact(v, ('schemaVersion', 'kind', *IDENTITY, 'taskId', 'creationKey', 'eventId',
                 'revision', 'previousRef', 'status', 'type', 'from', 'to', 'writer',
                 'createdAt', 'operationId', 'inputDigest', 'payload'))
    ds.version(v['schemaVersion']); ds.need(v['kind'] == 'kmad-handoff-event')
    for k in (*IDENTITY, 'taskId', 'eventId', 'operationId'): ds.uid(v[k])
    ds.need(v['eventId'] == v['operationId']); decimal(v['creationKey'], 1)
    ds.integer(v['revision']); ds.need(v['revision'] <= EVENT_LIMIT)
    ds.need(v['status'] in STATUSES and v['type'] in TYPES)
    participant(v['from']); participant(v['to']); participant(v['writer'], True)
    ds.need(all(v[k]['installationId'] == v['installationId'] for k in ('from', 'to', 'writer')))
    ds.text(v['createdAt']); hexhash(v['inputDigest']); payload(v['payload'])
    if v['revision'] == 1:
        ds.need(v['previousRef'] is None and v['status'] == 'READY')
    else:
        reference(v['previousRef'], True)
        ds.need(v['previousRef']['revision'] == v['revision'] - 1)
    ds.need(len(ds.encode(v)) <= REQUEST_LIMIT, 'SIZE_LIMIT')


def ref(event, raw):
    return dict(sharingId=event['sharingId'], taskId=event['taskId'], creationKey=event['creationKey'],
                eventId=event['eventId'], revision=event['revision'], sha256=hashlib.sha256(raw).hexdigest())


class Store:
    def __init__(self, d, expected, connection, registry, paths, cancelled, recheck):
        self.d, self.expected, self.connection, self.registry = d, expected, connection, registry
        self.paths, self.cancelled, self.recheck = paths, cancelled, recheck
        self.ids = dict(installationId=connection.installation,
                        **{k: expected[k] for k in ('documentId', 'workspaceId', 'projectId')})
        from .project_sharing import bindings
        self.stores=bindings(d)
        active=[(p,v) for p,v in self.stores if v['installationId']==connection.installation and not v['readOnly']]
        ds.need(len(active)<=1,'SHARING_SOURCE_CONFLICT')
        self.root=active[0][0] if active else d.data/'sharing'/'stores'/str(uuid.uuid4())
        self.tasks = self.root / 'tasks'
        self.binding = None

    def check_cancel(self):
        ds.need(self.cancelled is None or not self.cancelled.is_set(), 'CANCELLED')

    def directory(self, p):
        self.paths.check_path(p); ds.safe_root(p)
        return p

    def raw(self, p, limit=REQUEST_LIMIT):
        with safe_path(p).open('rb') as f:
            check_handle(p, f); raw = f.read(limit + 1)
        ds.need(len(raw) <= limit, 'HANDOFF_CORRUPT')
        return raw

    def bind(self, create=False):
        p = self.root / 'binding.json'
        if not p.exists():
            # A missing binding in a populated store is corruption, not an empty Project.
            ds.need(not self.tasks.exists() or not any(self.tasks.iterdir()), 'HANDOFF_CORRUPT')
            if not create: return False
            v = dict(kind='kmad-handoff-binding',schemaVersion=2,**self.ids,sharingId=self.root.name,readOnly=False)
            publish(p, v, None, validate_binding, self.recheck)
        v = ds.decode(self.raw(p)); validate_binding(v)
        ds.need(v['schemaVersion']==2 and all(v[k] == x for k, x in self.ids.items()) and v['sharingId']==self.root.name,
                'HANDOFF_BINDING_MISMATCH', BINDING_MESSAGE)
        ds.need(self.binding is None or self.binding == v, 'HANDOFF_BINDING_MISMATCH', BINDING_MESSAGE)
        self.binding = v
        return True

    def names(self):
        if not self.tasks.exists(): return
        self.directory(self.tasks)
        with os.scandir(self.tasks) as entries:
            for entry in entries:
                self.check_cancel()
                match = TASK_NAME.fullmatch(entry.name)
                ds.need(match is not None and entry.is_dir(follow_symlinks=False), 'HANDOFF_CORRUPT')
                key, tid = match.groups(); decimal(key, 1); ds.uid(tid)
                yield int(key), tid

    def folder(self, key, tid):
        decimal(str(key), 1); ds.uid(tid)
        return self.directory(self.tasks / (str(key) + '-' + tid))

    def files(self, folder):
        result, pending = {}, False
        with os.scandir(folder) as entries:
            for item in entries:
                self.check_cancel()
                safe_path(folder / item.name)
                if item.name.endswith('.tmp'):
                    pending = True; continue
                match = EVENT_NAME.fullmatch(item.name)
                ds.need(match is not None and item.is_file(follow_symlinks=False), 'HANDOFF_CORRUPT')
                revision, eid = int(match[1]), match[2]; ds.uid(eid)
                ds.need(1 <= revision <= EVENT_LIMIT and revision not in result, 'HANDOFF_CORRUPT')
                result[revision] = (folder / item.name, eid)
        ds.need(not result or set(result) == set(range(1, max(result) + 1)), 'HANDOFF_CORRUPT')
        ds.need(len({eid for _, eid in result.values()}) == len(result), 'HANDOFF_CORRUPT')
        return result, pending

    def event(self, files, revision, key, tid):
        p, eid = files[revision]; raw = self.raw(p)
        try:
            v = ds.decode(raw, REQUEST_LIMIT); validate_event(v)
            ds.need(all(v[k] == self.binding[k] for k in IDENTITY) and
                    v['creationKey'] == str(key) and v['taskId'] == tid and
                    v['revision'] == revision and v['eventId'] == eid)
        except (ds.DraftError, ValueError, KeyError, TypeError):
            raise ds.DraftError('HANDOFF_CORRUPT') from None
        return v, raw

    def checked_event(self, files, revision, key, tid, ready):
        v, raw = self.event(files, revision, key, tid)
        ds.need(v['from'] == ready['from'] and v['to'] == ready['to'], 'HANDOFF_CORRUPT')
        actor = {k: v['writer'][k] for k in ('installationId', 'participantId', 'role')}
        if revision == 1: ds.need(actor == v['from'], 'HANDOFF_CORRUPT')
        else:
            previous, previous_raw = self.event(files, revision - 1, key, tid)
            ds.need(v['previousRef'] == {k: ref(previous, previous_raw)[k]
                                        for k in ('eventId', 'revision', 'sha256')}, 'HANDOFF_CORRUPT')
            ds.need(previous['from'] == ready['from'] and previous['to'] == ready['to'], 'HANDOFF_CORRUPT')
            ds.need(transition(previous, v['status'], actor), 'HANDOFF_CORRUPT')
        return v, raw

    def task(self, key, tid):
        folder = self.folder(key, tid)
        files, pending = self.files(folder)
        if not files: return dict(folder=folder, files=files, pending=pending, key=key, tid=tid)
        ready, _ = self.event(files, 1, key, tid)
        self.checked_event(files, 1, key, tid, ready)
        head, raw = self.checked_event(files, max(files), key, tid, ready)
        return dict(folder=folder, files=files, pending=pending, key=key, tid=tid,
                    ready=ready, head=head, headRef=ref(head, raw))

    def find(self, tid, known=None):
        if known is not None:
            ds.need(self.binding is not None and known['sharingId'] == self.binding['sharingId'], 'HANDOFF_BINDING_MISMATCH', BINDING_MESSAGE)
            folder = self.tasks / (known['creationKey'] + '-' + tid)
            return self.task(int(known['creationKey']), tid) if folder.exists() else None
        found, pending = None, False
        for key, task_id in self.names():
            if task_id != tid: continue
            task = self.task(key, tid); pending |= task['pending']
            if task['files']:
                ds.need(found is None, 'HANDOFF_CORRUPT'); found = task
        if found is not None: found['pending'] |= pending
        return found or (dict(files={}, pending=True) if pending else None)

    def operation(self, task, operation_id):
        if not task: return None
        for revision, (_, eid) in task['files'].items():
            if eid != operation_id: continue
            v, raw = self.checked_event(task['files'], revision, task['key'], task['tid'], task['ready'])
            if all(v['writer'][k] == x for k, x in principal(self.connection).items()): return v, raw
        return None

    def read(self, args):
        s = args['selector']; known = s.get('eventRef')
        task = self.find(args['taskId'], known)
        head = task.get('headRef') if task else None
        if s['kind'] == 'operation':
            found = self.operation(task, s['operationId'])
            if not found:
                return dict(state='unknown' if task and task['pending'] else 'not-observed', currentHead=head,
                            notice='Absence is not proof of non-execution. Do not automatically reissue.')
        else:
            ds.need(task is not None and task['files'], 'HANDOFF_NOT_FOUND')
            revision = known['revision'] if known else task['head']['revision']
            ds.need(revision in task['files'], 'HANDOFF_NOT_FOUND')
            found = self.checked_event(task['files'], revision, task['key'], task['tid'], task['ready'])
            if known: ds.need(ref(*found) == known, 'HANDOFF_CORRUPT')
        return dict(state='committed', event=found[0], resultRef=ref(*found), currentHead=head)

    def participants(self, args):
        v, _ = self.registry.load()
        after = args.get('participantAfterId', '')
        ids = heapq.nsmallest(51, (pid for pid, p in v['participants'].items()
                                  if pid > after and p['status'] == 'active'))
        return dict(participants=[dict(participantId=pid, role=v['participants'][pid]['role'],
                    name=v['participants'][pid]['name'][:200],
                    nameTruncated=len(v['participants'][pid]['name']) > 200) for pid in ids[:50]],
                    nextParticipantAfterId=ids[49] if len(ids) > 50 else None)

    def listing(self, args):
        c = copy.deepcopy(args.get('cursor'))
        sid = self.binding['sharingId'] if self.binding else None
        if c: ds.need(c['sharingId'] == sid, 'HANDOFF_BINDING_MISMATCH', BINDING_MESSAGE)
        order = c['order'] if c else args.get('order', 'desc')
        upper = int(c['upperKey']) if c else max((key for key, _ in self.names()), default=0)
        position = int(c['afterKey'] if order == 'asc' else c['beforeKey']) if c else int(args.get('afterKey', '0')) if order == 'asc' else upper + 1
        ds.need(order != 'asc' or position <= upper)
        f = args.get('filter', {}); limit = args.get('limit', 20)
        names = ((key, tid) for key, tid in self.names()
                 if (position < key <= upper if order == 'asc' else 0 < key < position and key <= upper))
        selected = (heapq.nsmallest if order == 'asc' else heapq.nlargest)(limit + 1, names)
        ds.need(len({key for key, _ in selected}) == len(selected), 'HANDOFF_CORRUPT')
        result = dict(**self.participants(args), sharingId=sid,historyStores=[dict(sharingId=v['sharingId'],installationId=v['installationId'],readOnly=v['readOnly'] or v['installationId']!=self.connection.installation) for _,v in self.stores], tasks=[], order=order, upperKey=str(upper),
                      complete=True, nextCursor=None,
                      notice='Fixed creation-key range only; each head/status is observed on this page. Directory scan is O(N).')
        consumed = 0
        for key, tid in selected[:limit]:
            task = self.task(key, tid)
            if task['files']:
                h = task['head']
                if ('status' not in f or f['status'] == h['status']) and ('toParticipantId' not in f or f['toParticipantId'] == h['to']['participantId']):
                    item = dict(creationKey=str(key), headRef=task['headRef'], title=h['payload']['title'],
                                status=h['status'], **{'from': h['from'], 'to': h['to']})
                    # Reserve room for cursor and outer Project envelope.
                    if len(ds.encode(result)) + len(ds.encode(item)) + 4096 > PAGE_LIMIT: break
                    result['tasks'].append(item)
            consumed += 1; position = key
        if consumed < len(selected):
            result['complete'] = False
            result['nextCursor'] = dict(sharingId=sid, filter=f, order=order, upperKey=str(upper),
                **(dict(afterKey=str(position)) if order == 'asc' else dict(beforeKey=str(position), lowerKey='0')))
        return result

    def write(self, args):
        ds.need(not self.binding['readOnly'] and self.binding['installationId']==self.connection.installation,'HANDOFF_HISTORY_READ_ONLY')
        me = principal(self.connection)
        business = {k: v for k, v in args.items() if k not in ('expected', 'operationId')}
        digest = ds.digest(dict(**business, writer=me))
        task = self.find(args['taskId'])
        found = self.operation(task, args['operationId'])
        if found:
            ds.need(found[0]['inputDigest'] == digest, 'OPERATION_CONFLICT')
            ds.effect_committed()
            return dict(resultRef=ref(*found), inputDigest=digest, writer=found[0]['writer'],
                        replayed=True, currentHead=task['headRef'])
        from .project_file_input import materialize
        args=materialize('handoff_publish',args)
        ds.need(not task or all(eid != args['operationId'] for _, eid in task['files'].values()),
                'OPERATION_CONFLICT')
        parent = args['expectedParent']
        if parent is None:
            ds.need(not task or not task['files'], 'STALE')
            v, _ = self.registry.load(); to = v['participants'].get(args['toParticipantId'])
            ds.need(to is not None and to['status'] == 'active', 'HANDOFF_RECIPIENT_DENIED')
            sender, recipient = me, dict(installationId=self.connection.installation,
                                        participantId=args['toParticipantId'], role=to['role'])
            key = max((key for key, _ in self.names()), default=0) + 1
            ds.effect_started()
            self.tasks.mkdir(exist_ok=True); self.directory(self.tasks)
            folder = self.tasks / (str(key) + '-' + args['taskId'])
            folder.mkdir(); self.directory(folder)
            revision, previous = 1, None
        else:
            ds.need(task is not None and task.get('headRef') == parent, 'STALE')
            ds.need(transition(task['head'], args['status'], me), 'HANDOFF_TRANSITION_DENIED')
            ds.need(task['head']['revision'] < EVENT_LIMIT, 'HANDOFF_EVENT_LIMIT')
            sender, recipient = task['head']['from'], task['head']['to']
            key, folder = task['key'], task['folder']
            revision = task['head']['revision'] + 1
            previous = {k: parent[k] for k in ('eventId', 'revision', 'sha256')}
        event = dict(kind='kmad-handoff-event', schemaVersion=1,
                     **{k: self.binding[k] for k in IDENTITY}, taskId=args['taskId'], creationKey=str(key),
                     eventId=args['operationId'], operationId=args['operationId'], revision=revision,
                     previousRef=previous, status=args['status'], type=args['type'],
                     **{'from': sender, 'to': recipient}, writer=self.connection.provenance(),
                     createdAt=now(), inputDigest=digest, payload=copy.deepcopy(args['payload']))
        def before():
            self.check_cancel(); self.recheck(); self.registry.verify(self.connection, 'handoff_publish')
            self.bind(); self.directory(folder)
            current = self.find(args['taskId'])
            ds.need((current.get('headRef') if current else None) == parent, 'STALE')
        p = folder / (f'{revision:010d}-' + args['operationId'] + '.json')
        publish(p, event, None, validate_event, before)
        raw = self.raw(p); ds.need(raw == ds.encode(event), 'COMMIT_UNKNOWN')
        ds.effect_committed()
        result_ref = ref(event, raw)
        return dict(resultRef=result_ref, inputDigest=digest, writer=event['writer'],
                    replayed=False, currentHead=result_ref)


def transition(head, status, actor):
    return ((head['status'] in ('READY', 'CLAIMED', 'BLOCKED') and actor == head['to'] and
             status in ('CLAIMED', 'COMPLETE', 'BLOCKED')) or
            (head['status'] == 'COMPLETE' and actor == head['from'] and status == 'ACKNOWLEDGED'))


def operate(d, expected, op, args, connection, registry, cancelled, recheck, paths=None):
    ds.need(connection is not None, 'ROLE_CONNECTION_REQUIRED')
    ds.need(holds_lock(registry.lockpath) and holds_lock(d.lockpath), 'AUTH_LOCK_REQUIRED')
    registry.verify(connection, op)
    paths = paths or RuntimePaths.production()
    paths.validate(registry.root.parent / 'project-session.json')
    store = Store(d, expected, connection, registry, paths, cancelled, recheck)
    sid=args.get('sharingId') or (args.get('cursor') or {}).get('sharingId') or args.get('selector',{}).get('eventRef',{}).get('sharingId')
    if sid:
        chosen=next(((p,v) for p,v in store.stores if v['sharingId']==sid),None)
        ds.need(chosen is not None,'HANDOFF_NOT_FOUND');store.root,b=chosen;store.tasks=store.root/'tasks'
        store.ids={k:b[k] for k in store.ids}
    with paths.guard():
        paths.check_path(store.root)
        if not store.root.exists() and op != 'handoff_publish':
            if op == 'handoff_list': return store.listing(args)
            if args['selector']['kind'] == 'operation': return store.read(args)
            raise ds.DraftError('HANDOFF_NOT_FOUND')
        if not store.root.exists():ds.effect_started()
        store.root.mkdir(parents=True, exist_ok=True); store.directory(store.root)
        with locked(store.root / 'handoff.lock'):
            store.check_cancel(); recheck(); store.bind(op == 'handoff_publish')
            if op in ('handoff_list', 'handoff_read'):
                result = store.listing(args) if op == 'handoff_list' else store.read(args)
                store.check_cancel(); recheck(); store.bind()
                return result
            try: return store.write(args)
            except ds.DraftError as exc:
                if exc.code == 'COMMIT_UNKNOWN':
                    raise ds.DraftError('COMMIT_UNKNOWN', 'Read the same task/operation; preserve uncertainty and do not automatically reissue.') from None
                raise
