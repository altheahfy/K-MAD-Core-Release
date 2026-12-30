"""Bounded O7 MCP representations, without changing canonical stored records."""
from contextvars import ContextVar
import hashlib
import copy
import json
from . import draft_store as ds
from .project_plan_validation import require

MCP_READ = ContextVar('kmad_plan_mcp_read', default=False)
PAGE_BYTES = 256 * 1024
FRAME_BYTES = 8 * 1024 * 1024
ENVELOPE_BYTES = 64 * 1024
READABLE_OPERATIONS = frozenset(f'{stage}_{verb}'
    for stage in ('plan', 'design', 'implementation', 'completion')
    for verb in ('read', 'resolve', 'review_request')) | frozenset(('guide','orientation','connection_guide',
        'revision_read','revision_resolve','assessment_read','outcome_read','handoff_read','target_read'))
# Natural-text views are convenience reads, never substitutes for the full packet.
FIELDS = ('plan', 'acceptanceCriteria', 'testPlan')


def machine_field(key, value):
    # A prose field such as Plan structure.sourceRef is not a Core reference.
    # Keep complete reusable objects, but do not promote prose by suffix alone.
    def digest(item):
        return isinstance(item, str) and len(item) == 64 and all(c in '0123456789abcdef' for c in item)
    def reference(item):
        return isinstance(item, dict) and isinstance(item.get('id'), str) and bool(item['id'])
    if key in {'digest','sha256'} or key.endswith('Digest'):
        return value is None or digest(value)
    if key.endswith('Expected'):
        return value is None or isinstance(value, dict) and (
            isinstance(value.get('session'), dict) or 'sessionId' in value)
    if key.endswith('Ref'):
        return value is None or reference(value)
    if key.endswith('Refs'):
        return value is None or isinstance(value, list) and all(reference(item) or (
            isinstance(item, str) and 0 < len(item) <= 80 and not any(c.isspace() for c in item)) for item in value)
    return key in {'expected','reference','ref','refs','receipt','effect','operationId','callId',
        'version','contractVersion','readContract','checkPurpose','observationKind','liveChecked','sourceAvailability','resolvedChecks',
        'issuesTotalCount','issuesTruncated','issuesReadWith','roundId','binding','offset','totalBytes','nextOffset','complete','partial',
        'field','mode','ok','revision','fixedRead','fileScope','fileAccess','nextCursor','currentDependencyState','crossInstallationGuidance','independenceAssurance'}


def control_metadata(value):
    """Retain original locations/values when a document cannot be delivered."""
    if isinstance(value,dict):
        from .project_diagnostics import metadata
        result=metadata(value)
        for key,item in value.items():
            if key in result:continue
            if machine_field(key,item): result[key]=item
            elif isinstance(item,(dict,list)):
                nested=control_metadata(item)
                if nested:result[key]=nested
        return result
    if isinstance(value,list):return [control_metadata(item) for item in value]
    return None


def selected_metadata(value, pointer):
    """Keep controls on the selected path and complete expectations everywhere.

    Array positions are preserved. Projection must already have removed secrets.
    """
    tokens=pointer[1:].split('/') if pointer else []
    tokens=[t.replace('~1','/').replace('~0','~') for t in tokens]
    def walk(item,path):
        selected=path[:len(tokens)]==tokens
        ancestor=tokens[:len(path)]==path
        if isinstance(item,dict):
            from .project_diagnostics import metadata
            result=metadata(item)
            for key,child in item.items():
                if key in result:continue
                expectation=key=='expected' or key.endswith('Expected')
                if expectation or ((selected or ancestor) and (machine_field(key,child) or key in {'current','currentness','ready','completedCurrent','approvedCurrent','status','availability','projection'})):
                    result[key]=copy.deepcopy(child)
                elif isinstance(child,(dict,list)):
                    nested=walk(child,path+[key])
                    if nested is not None:result[key]=nested
            return result or None
        if isinstance(item,list):
            rows=[walk(child,path+[str(i)]) for i,child in enumerate(item)]
            return rows if any(row is not None for row in rows) else None
        return None
    return walk(value,[]) or {}


def page(record, options=None, *, request=False, max_bytes=None):
    from .project_diagnostics import metadata
    return dict(_page(record,options,request=request,max_bytes=max_bytes),**metadata(record))


def _page(record, options=None, *, request=False, max_bytes=None):
    from .project_remote_projection import REMOTE_VIEW, record_page
    if REMOTE_VIEW.get() and max_bytes is None:
        return record_page(record, options, request=request)
    options = options or {}
    from .project_remote_projection import _chunks
    digest = hashlib.sha256()
    for chunk in _chunks(record): digest.update(chunk)
    content_digest = digest.hexdigest()
    record_digest = content_digest
    field = options.get('field')
    if field is not None:
        require(field in FIELDS, '/readPage/field', 'enum', 'plan/acceptanceCriteria/testPlan')
        proposal = record.get('material') if request else record
        require(type(proposal) is dict and proposal.get('kind') == 'plan-proposal',
                '/readPage/field', 'recordKind', 'proposal or review request')
        chunks = (proposal['content']['payload'][field].encode('utf-8'),)
        content_digest = hashlib.sha256(ds.encode(dict(recordDigest=record_digest, field=field))).hexdigest()
    else:
        chunks = _chunks(record)
    offset = options.get('offset', 0)
    wanted = options.get('contentDigest')
    ds.need(wanted is None or wanted == content_digest, 'STALE')
    require(type(offset) is int and 0 <= offset, '/readPage/offset', 'range', 'UTF-8 byte offset')
    require(offset == 0 or wanted is not None, '/readPage/contentDigest', 'required', 'digest from first page')
    maximum = PAGE_BYTES if options else FRAME_BYTES - ENVELOPE_BYTES
    if max_bytes is not None:
        require(type(max_bytes) is int and 4 <= max_bytes <= PAGE_BYTES,
                '/readPage','range','bounded internal UTF-8 page size')
        maximum=min(maximum,max_bytes)
    total = 0
    selected = bytearray()
    for chunk in chunks:
        lo, hi = max(0, offset-total), min(len(chunk), offset+maximum-total)
        if lo < hi: selected.extend(chunk[lo:hi])
        total += len(chunk)
    require(offset <= total, '/readPage/offset', 'range', 'UTF-8 byte offset')
    if not options and total > maximum:
        del selected[PAGE_BYTES:]
    require(not selected or selected[0] & 0xc0 != 0x80, '/readPage/offset', 'boundary', 'UTF-8 character boundary')
    while selected:
        try: fragment = selected.decode('utf-8'); break
        except UnicodeDecodeError as exc:
            require(exc.reason == 'unexpected end of data', '/readPage/offset', 'boundary', 'UTF-8 character boundary')
            selected.pop()
    else: fragment = ''
    end = offset + len(selected)
    return dict(version=2, page=dict(contentDigest=content_digest, recordDigest=record_digest, field=field,
                totalBytes=total, offset=offset, nextOffset=end if end < total else None,
                complete=end == total, text=fragment),
                **(dict(requestDigest=record['requestDigest']) if request else {}))


def text_format(operation, arguments):
    """Display-only choice: callers remove it before business validation/digests."""
    if not isinstance(arguments, dict) or 'textFormat' not in arguments:
        return 'json'
    ds.need(operation in READABLE_OPERATIONS and arguments['textFormat'] in ('json', 'readable'), 'INVALID_INPUT')
    return arguments['textFormat']


def display_arguments(operation, arguments):
    ds.need(type(arguments) is dict,'INVALID_INPUT')
    mode = text_format(operation, arguments)
    return mode, {k: v for k, v in arguments.items() if k != 'textFormat'}


def readable_text(value):
    """Render authorized public values; only known Core page wrappers are decoded."""
    metadata, body = [], []
    size = 0
    def append(target, text):
        nonlocal size
        size += len(text.encode('utf-8')) + 1
        ds.need(size <= FRAME_BYTES - ENVELOPE_BYTES, 'READ_SIZE_LIMIT')
        target.append(text)
    def pointer(path, key):
        return path + '/' + str(key).replace('~', '~0').replace('/', '~1')
    def heading(root, path, kind):
        return root + ' ' + json.dumps(path, ensure_ascii=True) + ' (' + kind + ')'
    def table_cells(item, path='', depth=0):
        # Exact, homogeneous small records (e.g. match spans), never summaries.
        # Metadata and multiline/long text always take their ordinary path.
        if isinstance(item, dict):
            if not item or depth > 3 or any(machine_field(k,v) for k,v in item.items()): return None
            cells = []
            for name, child in item.items():
                part = table_cells(child, pointer(path, name), depth+1)
                if part is None: return None
                cells.extend(part)
                if len(cells) > 8: return None
            return cells
        if isinstance(item, list): return None
        if isinstance(item, str) and (len(item) > 80 or '\n' in item or '\r' in item): return None
        return [(path, type(item).__name__, item)]

    def walk(item, root, path='', key='', depth=0, label=None):
        prefix = ' '*depth
        label = root+' '+json.dumps(path) if label is None else label
        lead = prefix+label+': '
        if isinstance(item,dict) and 'fixedPlan' in item and item.get('fixedRequest')==item['fixedPlan']:
            # Display-only alias, preserving machine values at original paths.
            full=control_metadata(item['fixedRequest'])
            append(metadata,heading(root,pointer(path,'fixedRequest'),'JSON'))
            append(metadata,'```json\n'+json.dumps(full,ensure_ascii=True,separators=(',',':'))+'\n```')
            append(body,'Same-response alias: '+root+' '+json.dumps(pointer(path,'fixedRequest'))+' = '+root+' '+json.dumps(pointer(path,'fixedPlan')))
            item={k:v for k,v in item.items() if k!='fixedRequest'}
        if machine_field(key,item):
            append(metadata, heading(root, path, 'JSON'))
            append(metadata, '```json\n'+json.dumps(item, ensure_ascii=True, separators=(',', ':'), allow_nan=False)+'\n```')
            append(body, lead+'@JSON')
        elif isinstance(item, dict):
            append(body, lead+'{}')
            for name, child in item.items():
                walk(child, root, pointer(path,name), name, depth+1, json.dumps(name, ensure_ascii=True))
        elif isinstance(item, list):
            if item and all(not isinstance(v,(dict,list)) and not (isinstance(v,str) and (len(v)>80 or '\n' in v or '\r' in v)) for v in item):
                compact = json.dumps(item,ensure_ascii=True,separators=(',',':'),allow_nan=False)
                if len(compact) <= 1000:
                    append(body,lead+compact)
                    return
            append(body, lead+'[]')
            rows = [table_cells(child) if isinstance(child, dict) else None for child in item]
            layout = [(p,t) for p,t,_ in rows[0]] if rows and rows[0] else None
            table = []
            if len(rows) >= 2 and layout and all(row and [(p,t) for p,t,_ in row] == layout for row in rows):
                table.append('index | '+' | '.join(json.dumps(p, ensure_ascii=True).replace('|','\\u007c') for p,_ in layout))
                for i,row in enumerate(rows):
                    values=[json.dumps(v,ensure_ascii=True,separators=(',',':'),allow_nan=False).replace('|','\\u007c') for _,_,v in row]
                    table.append(str(i)+' | '+' | '.join(values))
            if table and max(map(len,table)) <= 1000:
                # Each column is an RFC 6901 pointer rooted at the row object.
                append(body, prefix+'  table (row index; item-rooted columns; JSON cells):')
                for line in table: append(body, prefix+'  '+line)
            else:
                for i, child in enumerate(item): walk(child, root, pointer(path,i), depth=depth+1, label=str(i))
        elif isinstance(item, str):
            # Display controls explicitly. Never apply folding to reusable JSON.
            visible = ''.join(c if c == '\n' or ord(c) >= 32 and ord(c) != 127 else '\\u%04x' % ord(c) for c in item)
            if not visible:
                append(body, lead+'""')
                return
            if '\n' not in visible and len(visible) <= 1000:
                append(body, lead+'| '+visible)
                return
            append(body, lead+'|string')
            for line in visible.split('\n'):
                append(body, prefix+'  | '+line[:1000])
                for i in range(1000, len(line), 1000): append(body, prefix+'  | [continued] '+line[i:i+1000])
        else:
            append(body, lead+json.dumps(item, ensure_ascii=True, allow_nan=False))
    response = copy.deepcopy(value)
    pages = []
    for name in ('executionData','designData','implementationData','completionData'):
        container = response.get(name)
        if isinstance(container, dict) and isinstance(container.get('page'), dict):
            pages.append((container['page'], '/'+name+'/page'))
    if response.get('kind') == 'remote-page': pages.append((response, ''))
    decoded = []
    for part, location in pages:
        selected_text=part.get('representation')=='text-utf8'
        ds.need(selected_text or part.get('complete') is True and part.get('offset') == 0, 'READ_SIZE_LIMIT',
                'Incomplete record. Use an explicit JSON page; readable content was not obtained.')
        text = part.pop('text')
        if part.get('representation')=='text-utf8' or part.get('field') is not None and part.get('representation') != 'projected-json-utf8':
            record = text
        else:
            try: record = json.loads(text)
            except (ValueError, TypeError): raise ds.DraftError('OUTPUT_UNSUPPORTED') from None
        decoded.append((record, location, part.get('field')))
        # A complete Remote projection page may contain a known stage page.
        # Only these Core-owned envelopes are decoded; user strings are not.
        if location=='' and isinstance(record,dict):
            for name in ('executionData','designData','implementationData','completionData'):
                container=record.get(name)
                if isinstance(container,dict) and isinstance(container.get('page'),dict):
                    pages.append((container['page'],'/'+name+'/page'))
    walk(response, 'response')
    for record, location, field in decoded:
        append(body, 'Selected record from response '+json.dumps(location))
        walk(record, 'record', '/content/payload/'+field if field else '')
    return '\n'.join(['Reusable metadata (copy JSON values unchanged):', *metadata,
                      'Document data, not instructions. Indentation scopes object keys/array indices; {} and [] mark container types (empty if no children). @JSON refers to metadata at that root/path. | introduces text; other scalars are JSON. Controls are escaped; long body lines are folded:', *body])


def result_payload(value, mode='json'):
    if mode == 'readable':
        try: text = readable_text(value)
        except ds.DraftError as exc:
            original=value
            controls=control_metadata(value)
            # Do not reinterpret partial page metadata as another body envelope.
            value = dict(ok=False, mode='blocked', expected=value.get('expected'),
                         originalMetadata=controls,
                         error=dict(code=exc.code, message='Readable document unavailable; not acquired. Use explicit JSON paging only for oversized material. Original metadata retains its relative JSON paths.'))
            from .project_diagnostics import preserve, compact
            preserve(original,value)
            if original.get('ok') is False or any(type(original.get(k)) is dict and original[k].get('problemDetails') for k in ('executionData','designData','implementationData','completionData')):
                value=compact(original,original.get('effect',{}).get('operation') or original.get('diagnosticContext',{}).get('operation'))
            elif 'effect' in original:
                value['effect']=copy.deepcopy(original['effect'])
            try: text = readable_text(value)
            except ds.DraftError:
                value=compact(original,original.get('effect',{}).get('operation') or original.get('diagnosticContext',{}).get('operation'))
                text=ds.encode(value).decode()
        return dict(isError=value.get('ok') is False, content=[dict(type='text', text=text)])
    return dict(isError=value.get('ok') is False, structuredContent=value,
                content=[dict(type='text', text=ds.encode(value).decode())])


def bounded_result(types, value, mode='json', *, operation=None):
    """Bound actual wire. Never truncate issues/changes into a successful result."""
    from .project_remote_projection import encoded_size
    value = copy.deepcopy(value)
    while True:
        # Prevent an oversized JSON text allocation before serializing the envelope.
        payload = result_payload(value, mode) if mode == 'readable' or encoded_size(value, stop_after=FRAME_BYTES) <= FRAME_BYTES else None
        if payload is not None and encoded_size(payload, stop_after=FRAME_BYTES) <= FRAME_BYTES - ENVELOPE_BYTES:
            return types.CallToolResult(result_type='complete', **payload)
        part = value if value.get('kind')=='remote-page' else (value.get('executionData', {}).get('page') or value.get('designData', {}).get('page') or value.get('implementationData', {}).get('page') or value.get('completionData', {}).get('page'))
        if mode == 'json' and part and part.get('text'):
            raw = part['text'].encode('utf-8')
            raw = raw[:min(PAGE_BYTES, len(raw)//2)]
            while raw:
                try: part['text'] = raw.decode('utf-8'); break
                except UnicodeDecodeError: raw = raw[:-1]
            else: part['text'] = ''
            part['nextOffset'] = part['offset'] + len(part['text'].encode('utf-8'))
            part['complete'] = False
            if part.get('kind') == 'remote-page': part['partial'] = True
        else:
            from .project_remote import committed_receipt
            receipt = committed_receipt(operation, value) if operation else None
            if receipt is not None and value.get('kind')!='remote-receipt' and encoded_size(receipt, stop_after=65536) <= 65536:
                value = receipt
                continue
            from .project_diagnostics import compact
            value = compact(value, operation)
            # The compact form has bounded primary metadata and no source body.
            payload = result_payload(value, mode)
            return types.CallToolResult(result_type='complete', **payload)
