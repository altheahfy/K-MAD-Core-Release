"""Private host initial adoption. No CLI/MCP operation is exported here.

Caller must hold session and document locks and own the native confirmation.
Core's ordinary operations establish real records in an unpublished root.
"""
import copy
import hashlib
import os
from pathlib import Path
import uuid
from datetime import datetime, timezone

from . import draft_store as ds
from .project_document import check_effect_path, publish, validate_document, safe_path
from .project_adapter import ProjectDefinitionAdapter, ProjectPanelValidator, validate_source
from .instance import establish_instance
from .store import MatrixStore
from .cognition import read_cognition


def location(document):
    return str(document.path.resolve())


def validate_tree(root):
    ds.safe_root(root)
    for entry in root.iterdir():
        if entry.is_dir():
            validate_tree(entry)
        else:
            safe_path(entry)


def validate_sidecar(document):
    ds.safe_root(document.data)
    for entry in document.data.iterdir():
        if entry.name=='sharing':
            from .project_sharing import validate
            validate(document);continue
        if entry.name == "revision" and (document.document["adoptionRef"] is not None or document.document.get('schemaVersion') == 4):
            ds.safe_root(entry)
            continue
        if entry.is_dir(): validate_tree(entry)
        else: safe_path(entry)
        if entry.name == 'definition.json':
            ds.need(entry.is_file(), 'INVALID_STATE')
        elif entry.name in ('state','recovery'):
            ds.need(entry.is_dir(), 'INVALID_STATE')
        else:
            ds.need(entry.name.startswith('pending-') and entry.is_dir(), 'UNKNOWN_SIDECAR_ENTRY')
            ds.uid(entry.name[len('pending-'):])


def inspect(document):
    document._load()
    return inspect_loaded(document)


def inspect_loaded(document, *, opening=False):
    value = document.document
    ref = value['adoptionRef']
    if value.get('schemaVersion') == 4:
        from .project_work_store import Store
        store = Store(document)
        if ref is not None:
            ds.need(store.manifest['domainRefs'].get('matrix') is not None, 'COMMON_MATRIX_MISSING')
        if opening:
            store.require_blob_directory()
        return 'adopted' if ref else 'draft'
    if ref is None:
        return 'blocked' if document.has_adoption_data() else 'draft'
    ds.need(document.data.is_dir(), 'CANONICAL_DATA_MISSING')
    ds.safe_root(document.data)
    validate_sidecar(document)
    source_path = safe_path(document.data / 'definition.json')
    if not source_path.exists():
        return 'blocked'
    adapter = ProjectDefinitionAdapter(source_path, value['workspace']['projects'][0]['id'])
    source = adapter.source()
    ds.need(source['documentId'] == value['documentId'] and
            source['documentPath'] == ref['documentPath'], 'SOURCE_LOCATION_CHANGED')
    root = document.data / 'state'
    if not root.exists():
        return 'blocked'
    ds.safe_root(root)
    ds.need(set(p.name for p in root.iterdir()) ==
            {'instance-established.json','instance.json','assessments.json'}, 'INVALID_STATE')
    result = read_cognition(root, ref['instanceId'], adapter)
    ds.need(result.status in (200, 409), 'INVALID_STATE')
    body = ds.decode(result.body, 16 * 1024 * 1024)
    ds.need(body['identity']['components']['panelValidator'] == ProjectPanelValidator.component_id, 'INVALID_STATE')
    return 'adopted'


def preview(document):
    document._load()
    value = document.document
    ds.need(inspect(document) == 'draft', 'ALREADY_ADOPTED')
    p = value['workspace']['projects'][0]
    ds.need(p['saved'] is not None and p['saved'] == p['working'], 'SAVE_REQUIRED')
    ds.need(any(c['applies'] == 'YES' for c in p['saved']['content']['cells']), 'NO_ACTIVE_CELLS')
    return dict(documentId=value['documentId'], documentRevision=value['documentRevision'],
                documentPath=location(document), rawSha256=hashlib.sha256(document.path.read_bytes()).hexdigest(),
                projectId=p['id'], sourceRevision=p['saved']['revision'],
                contentDigest=ds.digest(p['saved']['content']), content=copy.deepcopy(p['saved']['content']))


def adopt(document, reviewed, *, fault=lambda stage: None):
    """Only invoked by private host after the native confirmation succeeds."""
    if document.document.get('schemaVersion')==4:return common_adopt(document,reviewed,fault=fault)
    current = preview(document)
    ds.need(current == reviewed, 'REVIEW_STALE')
    w = document.document['workspace']; p = w['projects'][0]
    source = dict(kind='kmad-project-definition', schemaVersion=1, projectId=p['id'],
                  documentId=document.document['documentId'], documentPath=location(document),
                  sourceRevision=p['saved']['revision'], sourceContentDigest=ds.digest(p['saved']['content']),
                  acceptedAt=datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
                  acceptedBy='Operator via native Project confirmation',
                  origin=copy.deepcopy(document.document['origin']), content=copy.deepcopy(p['saved']['content']))
    validate_source(source)
    old = document.path.read_bytes()
    value = copy.deepcopy(document.document)
    value['documentRevision'] += 1
    value['adoptionRef'] = dict(definitionDigest=ds.digest(source),
                               instanceId='project-' + value['documentId'], documentPath=location(document))
    publish(document.path, value, old, validate_document)
    document.document = value
    fault('reference')
    check_effect_path(document.data)
    document.data.mkdir(exist_ok=True)
    ds.safe_root(document.data)
    publish(document.data / 'definition.json', source, None, validate_source)
    fault('source')
    return finish(document, source, fault=fault)


def check_initial(document, source, root):
    validate_tree(root)
    ds.need(set(p.name for p in root.iterdir()) ==
            {'instance-established.json','instance.json','assessments.json'}, 'INVALID_STATE')
    adapter = ProjectDefinitionAdapter(document.data / 'definition.json', source['projectId'])
    iid = document.document['adoptionRef']['instanceId']
    checked = read_cognition(root, iid, adapter)
    ds.need(checked.status == 200, 'INVALID_STATE')
    body = ds.decode(checked.body, 16 * 1024 * 1024)
    definition = adapter.load()
    initial = dict(status='unassessed',gap='',reason='',revision=0,
                   actor=source['acceptedBy'],updatedAt=source['acceptedAt'])
    ds.need(body['currentness'] == 'CURRENT' and body['binding']['bindingRevision'] == 0 and
            body['assessment']['lastDefinitionReview'] is None and
            body['identity']['actor'] == source['acceptedBy'] and
            body['identity']['establishedAt'] == source['acceptedAt'] and
            body['identity']['components']['panelValidator'] == ProjectPanelValidator.component_id and
            set(body['assessment']['cells']) == {c.key for c in definition.cells} and
            all(c == initial for c in body['assessment']['cells'].values()),
            'INVALID_STATE')
    ds.need(adapter.source() == source and ds.digest(source) ==
            document.document['adoptionRef']['definitionDigest'], 'REVIEW_STALE')
    ds.need(ds.decode(document.path.read_bytes(), 17 * 1024 * 1024) == document.document, 'REVIEW_STALE')
    return adapter, iid


def publish_pending(document, source, pending, fault=lambda stage: None):
    adapter, iid = check_initial(document, source, pending)
    root = document.data / 'state'
    fault('before-publication')
    check_initial(document, source, pending)
    ds.need(not root.exists(), 'CANONICAL_CONFLICT')
    check_effect_path(root)
    ds.effect_started()
    os.rename(pending, root)
    fault('published')
    try: check_initial(document, source, root)
    except (OSError,ds.DraftError) as exc:
        raise ds.DraftError('ADOPTION_UNCERTAIN') from exc
    ds.effect_committed()
    return dict(instanceId=iid, stateRoot=str(root), definitionSource=adapter.definition_source)


def finish(document, source, *, fault=lambda stage: None):
    """Create a fresh isolated state; never overwrite an existing canonical root."""
    root = document.data / 'state'
    ds.need(not root.exists(), 'CANONICAL_CONFLICT')
    pending = document.data / ('pending-' + str(uuid.uuid4()))
    check_effect_path(pending)
    pending.mkdir()
    adapter = ProjectDefinitionAdapter(document.data / 'definition.json', source['projectId'])
    adapter.load()
    iid = document.document['adoptionRef']['instanceId']
    establish_instance(pending, iid, adapter, ProjectPanelValidator(), source['acceptedBy'], source['acceptedAt'])
    fault('instance')
    MatrixStore(pending, adapter, iid).initialize(source['acceptedBy'], source['acceptedAt'])
    fault('assessment')
    return publish_pending(document, source, pending, fault)


def resume(document, *, cancel=False):
    """Private native-confirmed recovery only; preserve all previous remnants."""
    document._load()
    ref = document.document['adoptionRef']
    ds.need(ref is not None, 'ADOPTION_INCOMPLETE_OR_MISSING')
    ds.need(not (document.data / 'state').exists(), 'ALREADY_ADOPTED')
    source_path = document.data / 'definition.json'
    source = None
    if source_path.exists():
        source = ProjectDefinitionAdapter(source_path, document.document['workspace']['projects'][0]['id']).source()
        ds.need(ds.digest(source) == ref['definitionDigest'], 'CANONICAL_CONFLICT')
        p = document.document['workspace']['projects'][0]
        ds.need(source['documentId'] == document.document['documentId'] and
                source['documentPath'] == ref['documentPath'] and p['saved'] is not None and
                source['content'] == p['saved']['content'] and source['sourceRevision'] == p['saved']['revision'],
                'CANONICAL_CONFLICT')
    check_effect_path(document.data)
    document.data.mkdir(exist_ok=True)
    ds.safe_root(document.data)
    validate_sidecar(document)
    pending_dirs = list(document.data.glob('pending-*'))
    if not cancel and source is not None:
        complete = []
        for pending in pending_dirs:
            try:
                check_initial(document, source, pending)
                complete.append(pending)
            except ds.DraftError:
                pass
        ds.need(len(complete) <= 1, 'CANONICAL_CONFLICT')
        if complete:
            ds.need(len(pending_dirs) == 1, 'CANONICAL_CONFLICT')
            return publish_pending(document, source, complete[0])
    recovery = document.data / 'recovery'
    check_effect_path(recovery)
    recovery.mkdir(exist_ok=True)
    ds.safe_root(recovery)
    for pending in pending_dirs:
        ds.safe_root(pending)
        check_effect_path(pending)
        ds.effect_started()
        os.rename(pending, recovery / pending.name)
    if cancel:
        if source_path.exists():
            check_effect_path(source_path)
            ds.effect_started()
            os.rename(source_path, recovery / ('definition-' + str(uuid.uuid4()) + '.json'))
        old = document.path.read_bytes()
        value = copy.deepcopy(document.document)
        value['adoptionRef'] = None
        value['documentRevision'] += 1
        publish(document.path, value, old, validate_document)
        ds.effect_committed()
        return dict(cancelled=True)
    ds.need(source is not None, 'ADOPTION_INCOMPLETE_OR_MISSING', 'Cancel and review the saved Draft again')
    return finish(document, source)


def common_adopt(document, reviewed, *, fault=lambda stage:None):
    """Initial native confirmation, with no new independent-review gate."""
    from .project_work import Owner, transaction, uid, now
    from .project_work_domain import apply
    current=preview(document);ds.need(current==reviewed,'REVIEW_STALE')
    owner=Owner(document);operation_id=str(uuid.uuid5(uuid.UUID(document.document['documentId']),ds.digest(reviewed)))
    prior=owner.store.operation(operation_id)
    with transaction(owner,operation_id,prior['receipt']):
        content=owner.material(dict(content=dict(text=ds.encode(reviewed['content']).decode('utf-8'))))
        subject=dict(documents=dict(matrix=dict(ref=content)))
        decision=owner.store.record('decision',dict(id=uid(),revision=1,stage='matrix-revision',subjectRef=None,
            basis={},conditions=[],contributors=document.document.get('participantHistory',{}).get('contributors',[]),
            operatorConfirmed=True,initialAdoption=True,reviewed=reviewed,createdAt=now()))
        owner.m['decisionRefs']['matrix-revision']=decision
        value=copy.deepcopy(document.document);apply(owner,'matrix-revision',subject,decision,value)
        fault('prepared')
        def recheck():
            ds.need(preview(document)==reviewed,'REVIEW_STALE');fault('before-publication')
        return owner.store.commit(operation_id,dict(role='operator'),ds.digest(reviewed),dict(decisionRef=decision),document=value,before_publish=recheck)
