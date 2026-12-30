"""Project-side HANDOFF stores and bounded, atomic import of nonsecret history.

Store bindings are the catalog. No second registry and no credential import.
"""
import copy
import hashlib
import os
from pathlib import Path
import uuid
from . import draft_store as ds
from .project_document import safe_path,locked,publish,check_handle,check_effect_path

MAX_STORES=32
MAX_SNAPSHOT=64*1024*1024


def read_binding(path):
    with safe_path(path).open('rb') as stream:
        check_handle(path,stream);raw=stream.read(65537)
    return ds.decode(raw,65536)


def logical(d):
    return dict(documentId=d.document['documentId'],workspaceId=d.document['workspace']['workspaceId'],projectId=d.document['workspace']['selectedProjectId'])


def bindings(d):
    root=d.data/'sharing'
    if not root.exists():return []
    ds.safe_root(root);result=[]
    for entry in root.iterdir():
        if entry.name=='sharing.lock':safe_path(entry);continue
        if entry.name.startswith('staging-'):
            # Unpublished import trees are inert. Never walk their history on open.
            ds.uid(entry.name[8:]);ds.safe_root(entry);continue
        ds.need(entry.name=='stores' and entry.is_dir(),'SHARING_SOURCE_CORRUPT');ds.safe_root(entry)
        for folder in entry.iterdir():
            ds.need(len(result)<MAX_STORES,'SIZE_LIMIT');ds.uid(folder.name);ds.safe_root(folder)
            p=safe_path(folder/'binding.json')
            if not p.exists():continue  # Interrupted store creation: not published.
            v=read_binding(p)
            from .project_handoff import validate_binding
            validate_binding(v)
            ds.need(v['schemaVersion']==2 and v['sharingId']==folder.name and all(v[k]==x for k,x in logical(d).items()),'HANDOFF_BINDING_MISMATCH')
            result.append((folder,v))
    return result


def validate(d):
    # Sharing is coordination data, not a prerequisite for reading the Project.
    # Check its envelope only; the HANDOFF operation diagnoses invalid bindings
    # and validates the requested events. Do not traverse task or staging trees.
    root=d.data/'sharing'
    ds.safe_root(root)
    try:bindings(d)
    except (ds.DraftError,OSError):pass


def snapshot(d,root):
    from .project_handoff import Store,validate_binding,REQUEST_LIMIT
    from .project_runtime_paths import RuntimePaths
    root=Path(root);ds.safe_root(root)
    p=safe_path(root/'binding.json');binding=read_binding(p);validate_binding(binding)
    ds.need(all(binding[k]==v for k,v in logical(d).items()),'HANDOFF_BINDING_MISMATCH')
    store=object.__new__(Store);store.root=root;store.tasks=root/'tasks';store.binding=binding;store.cancelled=None
    store.paths=getattr(d,'runtime_paths',None) or RuntimePaths.production()
    files={};total=0
    for item in root.iterdir():
        ds.need(item.name in ('binding.json','legacy-binding.json','handoff.lock','tasks') or item.name.endswith('.tmp'),'SHARING_SOURCE_CORRUPT')
        if item.is_dir():ds.need(item.name=='tasks','SHARING_SOURCE_CORRUPT');ds.safe_root(item)
        else:safe_path(item)
    def take(path):
        nonlocal total
        with safe_path(path).open('rb') as stream:
            check_handle(path,stream);raw=stream.read(REQUEST_LIMIT+1)
        ds.need(len(raw)<=REQUEST_LIMIT,'SIZE_LIMIT');total+=len(raw);ds.need(total<=MAX_SNAPSHOT,'SIZE_LIMIT')
        files[path.relative_to(root).as_posix()]=raw
        ds.need(len(files)<=100000,'SIZE_LIMIT')
    take(p)
    if (root/'legacy-binding.json').exists():take(root/'legacy-binding.json')
    for item in root.glob('*.tmp'):take(item)
    for key,tid in store.names():
        task=store.task(key,tid)
        # Preserve unpublished keys/uncertainty without treating temporary bytes
        # as events. Automatic migration must not reuse an interrupted key.
        files[task['folder'].relative_to(root).as_posix()+'/']=None
        ds.need(len(files)<=100000,'SIZE_LIMIT')
        for item in task['folder'].glob('*.tmp'):take(item)
        for revision,(path,eid) in task['files'].items():
            store.checked_event(task['files'],revision,key,tid,task['ready']);take(path)
    return binding,files


def import_history(d,source,*,automatic=False,fault=lambda stage:None):
    """Native caller holds Project lock. Manual imports are read-only history."""
    from .project_handoff import validate_binding
    from .project_target_binding import root_identity
    root=d.data/'sharing';check_effect_path(root);root.mkdir(parents=True,exist_ok=True);ds.safe_root(root)
    source=Path(source);ds.safe_root(source)
    with locked(root/'sharing.lock'),locked(source/'handoff.lock'):
        binding,files=snapshot(d,source)
        if automatic:
            ds.need(binding['schemaVersion']==1 and binding['sourceDirectoryIdentity']==root_identity(d.root) and
                binding['sourceFileName']==d.path.name and binding['storageDirectoryIdentity']==root_identity(source),'HANDOFF_BINDING_MISMATCH')
        destination=root/'stores'/binding['sharingId']
        converted=dict(kind='kmad-handoff-binding',schemaVersion=2,**{k:binding[k] for k in ('installationId','documentId','workspaceId','projectId','sharingId')},readOnly=not automatic)
        preserved=files.pop('binding.json')
        if binding['schemaVersion']==1:files['legacy-binding.json']=preserved
        else:converted['readOnly']=True
        files['binding.json']=ds.encode(converted)
        if destination.exists():
            existing=snapshot(d,destination)[1]
            ds.need(existing==files,'SHARING_SOURCE_CONFLICT');return dict(sharingId=binding['sharingId'],replayed=True)
        ds.need(len(bindings(d))<MAX_STORES,'SIZE_LIMIT')
        stage=root/('staging-'+str(uuid.uuid4()))
        check_effect_path(stage)
        stage.mkdir();ds.effect_started()
        for name,raw in files.items():
            path=stage/name
            check_effect_path(path)
            path.parent.mkdir(parents=True,exist_ok=True);ds.safe_root(path.parent)
            if raw is None:path.mkdir(exist_ok=True);ds.safe_root(path);continue
            with safe_path(path).open('xb') as stream:stream.write(raw);stream.flush();os.fsync(stream.fileno())
        fault('staged');snapshot(d,stage)
        again=snapshot(d,source)[1];original=dict(files);original['binding.json']=preserved
        if binding['schemaVersion']==1:original.pop('legacy-binding.json',None)
        ds.need(again==original,'SHARING_SOURCE_CONFLICT');fault('verified')
        check_effect_path(destination)
        destination.parent.mkdir(exist_ok=True);ds.safe_root(destination.parent)
        check_effect_path(destination)
        os.rename(stage,destination)
        fault('published');ds.need(snapshot(d,destination)[1]==files,'COMMIT_UNKNOWN');ds.effect_committed()
        return dict(sharingId=binding['sharingId'],replayed=False)


def migrate_on_open(d,paths,installation):
    source=paths.root/'handoff'/installation/d.document['documentId']/d.document['workspace']['selectedProjectId']
    try:
        if bindings(d):return dict(state='present')
    except (ds.DraftError,OSError) as exc:
        return dict(state='unavailable',reason=getattr(exc,'code','IO_ERROR'))
    # Absence does not establish that this Project ever had legacy history.
    if not source.exists():return dict(state='absent')
    try:return dict(state='imported',**import_history(d,source,automatic=True))
    except (ds.DraftError,OSError) as exc:
        return dict(state='import-required',reason=getattr(exc,'code','IO_ERROR'),recovery='Projectメニューの「旧共有履歴を取り込む」からProject別共有フォルダを選択してください。')
