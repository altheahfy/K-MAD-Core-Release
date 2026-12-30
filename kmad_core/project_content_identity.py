"""Location-independent content evidence; live access guards remain in scan owners."""
from . import draft_store as ds
from .plan_governance import digest


def scan_identity(scan):
    from .project_source_scan import validate,relative
    ds.need(scan.get('version') in (1,2,3),'SCAN_VERSION_UNSUPPORTED')
    req=scan['request'];validate(req);coverage=scan['coverage']
    rows=[];skipped=[]
    for source,target in ((coverage['inventory'],rows),(coverage['skipped'],skipped)):
        for row in source:
            name=relative(row['path']).as_posix();sha=row['digest']
            ds.need(len(sha)==64 and all(c in '0123456789abcdef' for c in sha),'EVIDENCE_CONTENT_UNVERIFIED')
            target.append(dict(path=name,sha256=sha,**({'reason':row['reason']} if target is skipped else {})))
        target.sort(key=lambda x:x['path'])
        ds.need(len({x['path'] for x in target})==len(target),'EVIDENCE_CONTENT_UNVERIFIED')
    # Existing scan modes claim file/search results, not a Git state. HEAD/index
    # remain provenance, so an ordinary commit does not invalidate those claims.
    return dict(version=1,rootKind='target',request=req,inventory=rows,skipped=skipped,
        coveragePolicy=dict(version=1,mode=req['mode'],paths=req['paths'],excludes=req['excludePrefixes']),repository=None)


def current_scope(document,root):
    from .project_source_scan import document_scope
    from .project_runtime_paths import RuntimePaths
    runtime=getattr(document,'runtime_paths',None) or RuntimePaths.production()
    scope=document_scope(document,runtime.session,runtime.root/'auth',root,paths=runtime)
    scope.paths.append(runtime.root)
    return scope


def evidence_identity(content):
    if 'scan' in content:return digest(scan_identity(content['scan']))
    if 'upstream' in content:return digest(content['upstream'])
    return digest(dict(files=content.get('files',[]),source=content.get('source'),claim=content.get('claim')))
