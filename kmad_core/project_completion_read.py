"""Read-only projections of the unchanged canonical Completion request."""
import hashlib
import re
from . import draft_store as ds
from .project_revision import hexhash
from .project_plan_read import page


def validate_view(view):
    if type(view) is dict and 'version' in view:
        from .project_protocol import validate_shape
        validate_shape(view,view_schema());return
    ds.need(type(view) is dict and view.get('kind') in ('index', 'value'))
    required = {'kind', 'requestDigest', 'pointer'} if view['kind'] == 'value' else {'kind'}
    allowed = required if view['kind'] == 'value' else {'kind', 'requestDigest'}
    ds.need(required <= set(view) <= allowed)
    if 'requestDigest' in view:
        hexhash(view['requestDigest'])
    if view['kind'] == 'value':
        ds.need(type(view['pointer']) is str and view['pointer'].startswith('/'))


def pointer_value(record, pointer):
    ds.need(type(pointer) is str and pointer.startswith('/'))
    value = record
    for token in pointer[1:].split('/'):
        ds.need(re.search(r'~(?![01])', token) is None)
        token = token.replace('~1', '/').replace('~0', '~')
        if type(value) is dict:
            ds.need(token in value)
            value = value[token]
        elif type(value) is list:
            ds.need(re.fullmatch(r'0|[1-9][0-9]*', token) is not None)
            ds.need(len(token) <= len(str(len(value))))
            index = int(token)
            ds.need(index < len(value))
            value = value[index]
        else:
            ds.need(False)
    return value


def project(record, view, options=None):
    validate_view(view)
    if view.get('version')==1:return selected(record,view,options)
    options = {} if options is None else options
    ds.need(type(options) is dict and set(options) <= {'offset', 'contentDigest'})
    ds.need(view.get('requestDigest', record['requestDigest']) == record['requestDigest'], 'STALE')
    # Includes requestDigest: exactly the legacy page(record, request=True) digest.
    record_digest = hashlib.sha256(ds.encode(record)).hexdigest()
    selector = view.get('pointer')
    if view['kind'] == 'value':
        value = pointer_value(record, selector)
    else:
        targets=record.get('priorTargets',[])
        value=dict(requestDigest=record['requestDigest'],recordDigest=record_digest,
            sections=[dict(pointer='/'+k.replace('~','~0').replace('/','~1'),bytes=len(ds.encode(v))) for k,v in record.items()],
            priorTargetCount=len(targets),priorTargets=[dict(index=i,target=r['target'],bodyPointer='/priorTargets/'+str(i)) for i,r in enumerate(targets)])
    binding = dict(version=1, kind=view['kind'], pointer=selector, recordDigest=record_digest, value=value)
    content_digest = hashlib.sha256(ds.encode(binding)).hexdigest()
    ds.need(options.get('contentDigest', content_digest) == content_digest, 'STALE')
    ds.need(options.get('offset', 0) == 0 or 'contentDigest' in options)
    # Reuse UTF-8 slicing and bounds, but bind continuation to the whole request and selector.
    result = page(value, {'offset': options.get('offset', 0),
                          'contentDigest': hashlib.sha256(ds.encode(value)).hexdigest()})
    result['page'].update(contentDigest=content_digest, recordDigest=record_digest)
    result.update(requestDigest=record['requestDigest'],
                  readView=dict(version=1, kind=view['kind'], pointer=selector))
    return result


def view_schema():
    from .draft_protocol import obj
    s=dict(type='string');h=dict(type='string',pattern='^[a-f0-9]{64}$')
    common=dict(version=dict(const=1),pointer=s,requestDigest=h,metadataMode=dict(enum=['full','selected']),
        cursor=obj(dict(viewDigest=h,position=dict(type='integer',minimum=0))))
    variants=[]
    for kind in ('index','value','text','search'):
        fields=dict(common,kind=dict(const=kind));required=['version','kind']
        if kind in ('value','text'):required.append('pointer')
        if kind in ('text','value'):fields.update(offset=dict(type='integer',minimum=0),maxBytes=dict(type='integer',minimum=4,maximum=256*1024))
        if kind=='search':fields['query']=dict(type='string',minLength=1,maxLength=1024);required.append('query')
        variants.append(obj(fields,required))
    return dict(oneOf=variants)


def history(refs,args,stage):
    """Keep legacy integer input, but issue source-bound object continuations."""
    key=ds.digest(dict(stage=stage,documentId=args['expected']['documentId'],roundId=args.get('roundId'),
                       filter=None,order='canonical-kind-order',refs=refs))
    cursor=args['cursor'];start=0
    if type(cursor) is dict:
        ds.exact(cursor,('listDigest','position'));ds.need(cursor['listDigest']==key,'STALE');start=cursor['position']
    elif cursor is not None:start=cursor
    ds.integer(start,0);end=min(len(refs),start+20)
    return dict(refs=refs[start:end],nextCursor=dict(listDigest=key,position=end) if end<len(refs) else None)


def selected(record,view,options=None):
    """Selection follows public projection; cursors bind the source and selector."""
    import time
    from .project_remote_projection import public_view
    from .project_plan_read import control_metadata, selected_metadata
    from .project_target_files import fragment
    public,projection=public_view(record)
    source_digest=ds.digest(record);public_digest=ds.digest(public)
    request_digest=record.get('requestDigest') if type(record) is dict else None
    ds.need('requestDigest' not in view or view['requestDigest']==request_digest,'STALE')
    pointer=view.get('pointer','');value=pointer_value(public,pointer) if pointer else public;kind=view['kind']
    mode=view.get('metadataMode','full');ds.need(mode in ('full','selected'))
    key=ds.digest(dict(sourceDigest=source_digest,publicDigest=public_digest,projectionVersion=projection['version'],
        kind=kind,pointer=pointer,query=view.get('query'),**({'metadataMode':mode} if mode=='selected' else {})))
    cursor=view.get('cursor');pos=0
    if cursor:ds.need(cursor['viewDigest']==key,'STALE');pos=cursor['position']
    options=options or {};ds.need(not options or set(options)<={'offset','contentDigest'},'INVALID_INPUT')
    ds.need(options.get('contentDigest',key)==key,'STALE')
    result=dict(readView=dict(version=1,kind=kind,pointer=pointer),viewDigest=key,recordDigest=source_digest,
        publicProjectionDigest=public_digest,projection=projection,
        metadata=selected_metadata(public,pointer) if mode=='selected' else control_metadata(public))
    from .project_diagnostics import metadata
    result.update(metadata(public))
    if 'metadataMode' in view:result.update(metadataMode=mode);result['readView']['metadataMode']=mode
    if request_digest is not None:result['requestDigest']=request_digest
    if kind in ('text','value'):
        if kind=='text':ds.need(type(value) is str,'INVALID_POINTER_TYPE');raw=value.encode('utf-8')
        else:raw=ds.encode(value)
        offset=view.get('offset',options.get('offset',pos));ds.need(offset==0 or cursor is not None or 'contentDigest' in options,'CURSOR_REQUIRED')
        part=fragment(raw,dict(offset=offset,maxBytes=view.get('maxBytes',64*1024)))
        result.update(page=dict(**part,contentDigest=key,recordDigest=source_digest,representation='text-utf8' if kind=='text' else 'projected-json-utf8'),
            nextCursor=dict(viewDigest=key,position=part['nextOffset']) if part['nextOffset'] is not None else None)
        return result
    deadline=time.monotonic()+5;rows=[];scanned=0;unscanned=[];next_position=None
    def nodes(item,path):
        yield path,item
        if type(item) is dict:
            for k,v in item.items():yield from nodes(v,path+'/'+k.replace('~','~0').replace('/','~1'))
        elif type(item) is list:
            for i,v in enumerate(item):yield from nodes(v,path+'/'+str(i))
    if kind=='index':
        for index,(path,item) in enumerate(nodes(value,pointer)):
            if index<pos:continue
            if len(rows)>=200 or time.monotonic()>deadline or scanned>=4*1024*1024:
                next_position=index;unscanned=[path];break
            size=len(ds.encode(item));scanned+=size
            row=dict(pointer=path,type='object' if type(item) is dict else 'array' if type(item) is list else 'string' if type(item) is str else 'scalar',bytes=size)
            if len(ds.encode(rows+[row]))>256*1024:next_position=index;unscanned=[path];break
            rows.append(row)
    else:
        base=0;query=view['query'].encode('utf-8')
        for path,item in nodes(value,pointer):
            if type(item) is not str:continue
            raw=item.encode('utf-8');end=base+len(raw)
            if end<=pos:base=end;continue
            at=max(0,pos-base)
            if time.monotonic()>deadline or scanned>=4*1024*1024:
                next_position=base+at;unscanned=[path];break
            limit=min(len(raw),at+4*1024*1024-scanned)
            while at<limit:
                if len(rows)>=100 or time.monotonic()>deadline:
                    next_position=base+at;unscanned=[path];break
                found=raw.find(query,at,limit)
                if found<0:
                    progress=limit if limit==len(raw) else max(at,limit-len(query)+1)
                    scanned+=progress-at;at=progress;break
                prefix=raw[:found].decode('utf-8');char=len(prefix)
                row=dict(pointer=path,byteOffset=found,line=prefix.count('\n')+1,column=char-prefix.rfind('\n'),context=item[max(0,char-80):char+len(view['query'])+80])
                if len(ds.encode(rows+[row]))>256*1024:next_position=base+at;unscanned=[path];break
                rows.append(row);advance=found+len(query);scanned+=advance-at;at=advance
            if next_position is not None:break
            if at<len(raw):next_position=base+at;unscanned=[path];break
            base=end
    result.update(entries=rows if kind=='index' else [],matches=rows if kind=='search' else [],
        scannedBytes=scanned,unscanned=unscanned,complete=next_position is None,partial=next_position is not None,
        nextCursor=dict(viewDigest=key,position=next_position) if next_position is not None else None)
    return result
