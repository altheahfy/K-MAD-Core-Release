"""Public views and UTF-8 pages. Canonical records and digests are never edited."""
import copy
import hashlib
import json
from contextvars import ContextVar
from pathlib import PureWindowsPath

from . import draft_store as ds

REMOTE_VIEW = ContextVar('kmad_remote_view', default=False)
PAGE_BYTES = 256 * 1024
WITHHELD = '[local source withheld]'


def _relative(path, root):
    ds.need(type(path) is str and type(root) is str, 'OUTPUT_UNSUPPORTED')
    try:
        value = PureWindowsPath(path).relative_to(PureWindowsPath(root))
        ds.need('..' not in value.parts, 'OUTPUT_UNSUPPORTED')
        return value.as_posix()
    except ValueError:
        raise ds.DraftError('OUTPUT_UNSUPPORTED') from None


def public_view(value):
    omitted = []

    def visit(item, pointer=''):
        if isinstance(item, list):
            return [visit(v, pointer+'/'+str(i)) for i, v in enumerate(item)]
        if not isinstance(item, dict):
            return item
        result = {}
        if item.get('kind') == 'plan-observation' and item.get('displaySummary') is True:
            content = item.get('content')
            ds.need(type(content) is dict, 'OUTPUT_UNSUPPORTED')
            projected = copy.deepcopy(content)
            if projected.get('provenance') == 'host':
                for location in ('scope', 'source'):
                    if location in projected:
                        projected[location] = WITHHELD
                        omitted.append(pointer+'/content/'+location)
                if isinstance(projected.get('target'), dict) and 'repoRoot' in projected['target']:
                    projected['target']['repoRoot'] = WITHHELD
                    omitted.append(pointer+'/content/target/repoRoot')
                return {**{k:visit(v,pointer+'/'+k) for k,v in item.items() if k != 'content'}, 'content':projected}
        if item.get('provenance') == 'host' and item.get('method') == 'bounded-file-hash/no-process':
            ds.need(type(item.get('scope')) is str and type(item.get('files')) is list, 'OUTPUT_UNSUPPORTED')
            result = {k: visit(v, pointer+'/'+k) for k,v in item.items() if k not in ('scope','source','files')}
            result.update(scope='[Project folder]', source=WITHHELD,
                files=[{**row, 'path': _relative(row['path'], item['scope'])} for row in item['files']])
            omitted.extend([pointer+'/scope', pointer+'/source'])
            return result
        # Only typed host observations are rewritten. Arbitrary user prose,
        # including strings which look like paths, keeps its original meaning.
        if item.get('provenance') == 'host' and 'scan' in item:
            ds.need(item.get('method') == 'bounded-source-scan/v2', 'OUTPUT_UNSUPPORTED')
            scan = item['scan']
            ds.need(type(scan) is dict and scan.get('version') in (1, 2, 3), 'OUTPUT_UNSUPPORTED')
            root = item.get('scope')
            result = {k: visit(v, pointer+'/'+k) for k, v in item.items() if k not in ('scope', 'source', 'files', 'scan')}
            result.update(scope='[Target code root]', source=WITHHELD)
            result['files'] = [{**row, 'path': _relative(row['path'], root)} for row in item.get('files', [])]
            public_scan = {k: v for k, v in scan.items() if k != 'hostPaths'}
            if isinstance(public_scan.get('target'), dict):
                public_scan['target'] = copy.deepcopy(public_scan['target'])
                for location in ('repoRoot', 'worktree', 'gitDir'):
                    if location in public_scan['target']:
                        public_scan['target'][location] = WITHHELD
                        omitted.append(pointer+'/scan/target/'+location)
                metadata = public_scan['target'].get('gitMetadata')
                if isinstance(metadata, dict):
                    for location in ('gitDir', 'commonDir'):
                        if location in metadata:
                            metadata[location] = WITHHELD
                            omitted.append(pointer+'/scan/target/gitMetadata/'+location)
            result['scan'] = visit(public_scan, pointer+'/scan')
            omitted.extend([pointer+'/scope', pointer+'/source', pointer+'/scan/hostPaths', pointer+'/scan/target/repoRoot'])
            return result
        if item.get('provenance') == 'host' and ('scope' in item or 'source' in item):
            raise ds.DraftError('OUTPUT_UNSUPPORTED')
        for key, child in item.items():
            here = pointer+'/'+key
            if key == 'upstreamContext' and isinstance(item.get('content'),dict) and 'upstream' in item['content'] and 'identity' in item and 'writer' in item:
                omitted.append(here)
                continue
            if key == 'hostPaths':
                # Unrecognized host observation shape: cannot safely project.
                raise ds.DraftError('OUTPUT_UNSUPPORTED')
            if key == 'content' and item.get('kind') in ('design-evaluation', 'implementation-evaluation', 'completion-evaluation') and isinstance(child, dict):
                # A verified dependency scope may now be copied by Core from a
                # private observation. Keep the saved value, not its host path,
                # in public read/selected-read results.
                projected = copy.deepcopy(child)
                checks, verdict = ('dependencyChecks', 'result') if item['kind'] == 'design-evaluation' else ('evidenceChecks', 'conclusion')
                for i, row in enumerate(projected.get('response', {}).get(checks, [])):
                    if row.get(verdict) == 'verified' and 'scope' in row:
                        row['scope'] = WITHHELD
                        omitted.append(here+f'/response/{checks}/{i}/scope')
                result[key] = visit(projected, here)
            elif key == 'definitionSource' and {'schemaVersion', 'instanceId', 'components'} <= item.keys():
                result[key] = WITHHELD
                omitted.append(here)
            elif key == 'targetCode' and isinstance(child, dict):
                projected = copy.deepcopy(child)
                if isinstance(projected.get('root'), dict) and 'path' in projected['root']:
                    projected['root']['path'] = WITHHELD
                    omitted.append(here+'/root/path')
                result[key] = visit(projected, here)
            elif key == 'targetBinding' and isinstance(child, dict):
                projected = copy.deepcopy(child)
                current = projected.get('current', {})
                if isinstance(current.get('root'), dict) and 'path' in current['root']:
                    current['root']['path'] = WITHHELD
                    omitted.append(here+'/current/root/path')
                if isinstance(current.get('metadata'), dict):
                    for location in ('gitDir', 'commonDir'):
                        if location in current['metadata']:
                            current['metadata'][location] = WITHHELD
                            omitted.append(here+'/current/metadata/'+location)
                result[key] = visit(projected, here)
            else:
                result[key] = visit(child, here)
        return result

    return visit(value), dict(version=1, omitted=omitted,
                              pathsRelativeTo='Source Scan: Target code root; context capture: Project folder', canonicalBytes=False)


def _chunks(value):
    encoder = json.JSONEncoder(ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)
    for text in encoder.iterencode(value):
        for offset in range(0, len(text), 16384):
            yield text[offset:offset+16384].encode('utf-8')


def encoded_size(value, *, stop_after=None):
    size = 0
    for chunk in _chunks(value):
        size += len(chunk)
        if stop_after is not None and size > stop_after: break
    return size


def excludes_secret(value, secret):
    needle = secret.encode('utf-8')
    carry = b''
    for chunk in _chunks(value):
        joined = carry+chunk
        if needle in joined: return False
        carry = joined[-max(0, len(needle)-1):]
    return True


def bounded_page(value, options=None, *, canonical_digest=None, whole=False):
    options = options or {}
    ds.need(type(options) is dict and {'offset'} <= options.keys() <= {'offset', 'viewDigest', 'maxBytes'}, 'INVALID_INPUT')
    offset = options['offset']; maximum = options.get('maxBytes', PAGE_BYTES)
    ds.need(type(offset) is int and offset >= 0 and type(maximum) is int and 4 <= maximum <= PAGE_BYTES, 'INVALID_INPUT')
    ds.need(offset == 0 or type(options.get('viewDigest')) is str, 'INVALID_INPUT')
    if whole:
        from .project_plan_read import FRAME_BYTES, ENVELOPE_BYTES
        maximum = FRAME_BYTES - ENVELOPE_BYTES
    digest = hashlib.sha256(); total = 0; selected = bytearray()
    for chunk in _chunks(value):
        digest.update(chunk)
        lo = max(0, offset-total); hi = min(len(chunk), offset+maximum-total)
        if lo < hi:
            selected.extend(chunk[lo:hi])
        total += len(chunk)
    actual = digest.hexdigest()
    if whole and total > maximum: del selected[PAGE_BYTES:]
    ds.need(options.get('viewDigest', actual) == actual, 'STALE_VIEW')
    ds.need(offset <= total, 'INVALID_INPUT')
    # A page must start at a codepoint boundary; only its right edge can shrink.
    ds.need(not selected or selected[0] & 0xc0 != 0x80, 'INVALID_INPUT')
    while selected:
        try:
            text = selected.decode('utf-8'); break
        except UnicodeDecodeError as exc:
            ds.need(exc.reason == 'unexpected end of data', 'INVALID_INPUT')
            selected.pop()
    else:
        text = ''
    end = offset+len(selected)
    return dict(kind='remote-page', viewDigest=actual, contentDigest=actual,
                recordDigest=canonical_digest, totalBytes=total, offset=offset,
                nextOffset=end if end < total else None, complete=end == total,
                partial=offset != 0 or end != total, text=text)


def record_page(record, options=None, *, request=False):
    """Called before the local reader serializes records into opaque fragments."""
    options = options or {}
    projected, projection = public_view(record)
    original_hash = hashlib.sha256()
    for chunk in _chunks(record): original_hash.update(chunk)
    original_digest = original_hash.hexdigest()
    field = options.get('field')
    if field is not None:
        # A field view is still JSON encoded so one exact digest/offset contract
        # covers all remote views. The representation is explicitly disclosed.
        proposal = projected.get('material') if request else projected
        ds.need(type(proposal) is dict and proposal.get('kind') == 'plan-proposal', 'INVALID_INPUT')
        projected = proposal['content']['payload'][field]
    page = bounded_page(projected, dict(offset=options.get('offset', 0),
                                       **({'viewDigest': options['contentDigest']} if 'contentDigest' in options else {})),
                        canonical_digest=original_digest, whole=not options)
    page['field'] = field
    page['representation'] = 'projected-json-utf8'
    return dict(version=2, page=page, projection=projection,
                **({'requestDigest': record['requestDigest']} if request else {}))
