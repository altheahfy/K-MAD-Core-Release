"""Outcome meaning on the common owner; no second store or admission path."""
import copy
from . import draft_store as ds
from .project_work import check
from .project_decisions import validate_cell_ref, cell_ref
from .project_plan_validation import diagnostic_field

TEXT_FIELDS=('outcome','route','scope','deferred','rationale')


def document_description():
    return ('Outcome JSON text has exactly schemaVersion:1, '+', '.join(k+':nonempty string (max 1048576 code points)' for k in TEXT_FIELDS)+
        ', origin:{type:"direct"} OR {type:"matrix",matrixRef:RecordRef,lead:CellRef,supporting:CellRef[]}. Direct forbids a matrix document. '
        'Matrix origin copies the adopted matrixRef and distinct active CellRefs from Matrix/Assessment reads. '
        'CellRef has key:string, cellId:UUID, semanticRevision:positive integer, activationId:UUID, assessmentRevision:nonnegative integer; copy the entire returned object unchanged. No invented approvals.')

def content(owner, subject):
    from .project_work_domain import parsed
    value = parsed(owner, subject, 'outcome')
    check(isinstance(value, dict), '/documents/outcome', 'structured Outcome JSON')
    check(set(value) == {'schemaVersion', 'outcome', 'route', 'scope', 'deferred', 'rationale', 'origin'},
          '/documents/outcome', 'Outcome four fields, rationale, origin and schemaVersion')
    check(type(value['schemaVersion']) is int and value['schemaVersion'] == 1,
          '/documents/outcome/schemaVersion', 'version 1')
    for name in TEXT_FIELDS:
        check(isinstance(value[name], str) and bool(value[name].strip()) and len(value[name]) <= 1024*1024,
              '/documents/outcome/'+name, 'nonempty text within the existing limit')
    origin = value['origin']
    check(isinstance(origin, dict), '/documents/outcome/origin', 'matrix or direct origin')
    if origin.get('type') == 'direct':
        check(set(origin) == {'type'} and 'matrix' not in subject['documents'],
              '/documents/outcome/origin', 'direct origin without fabricated Matrix dependency')
    else:
        check(origin.get('type') == 'matrix' and set(origin) == {'type', 'matrixRef', 'lead', 'supporting'},
              '/documents/outcome/origin', 'matrixRef, lead and supporting Cells')
        check(isinstance(origin['supporting'], list), '/documents/outcome/origin/supporting', 'Cell list')
        refs = [origin['lead'], *origin['supporting']]
        for i, ref in enumerate(refs):
            with diagnostic_field(
                    '/documents/outcome/origin/'+('lead' if i == 0 else 'supporting/'+str(i-1)),
                    'cell-reference', 'valid active Cell reference', 'strategy'):
                validate_cell_ref(ref)
        check(len({r['key'] for r in refs}) == len(refs), '/documents/outcome/origin', 'distinct selected Cells')
    return value


def _saved_basis(owner, body, decision, subject):
    """Adopted bytes and approval provenance; current Matrix freshness is separate."""
    check(body['subjectRef']==decision['subjectRef'] and decision['stage']=='outcome' and
          body['content']==content(owner,subject), '/outcomeRef', 'matching adopted Outcome and subject')
    refs=[*subject.get('adoptedMaterials',[]),*[c['ref'] for n,c in subject['documents'].items() if n!='matrix']]
    check(body['acceptedBasis']['materialRefs']==refs and
          body['acceptedBasis']['origin']==body['content']['origin']['type'],
          '/outcomeRef','fixed adopted material set')
    for i,ref in enumerate(refs):
        owner.require_record(ref,'/acceptedBasis/materialRefs/'+str(i),binding=True)
    return refs


def basis(owner, value, subject, *, refresh=False):
    origin = value['origin']
    refs = [*subject.get('adoptedMaterials', []), *[c['ref'] for n, c in subject['documents'].items() if n != 'matrix']]
    if refresh:
        adopted=owner.store.resolve(owner.m['domainRefs']['outcome'])
        check(adopted['decisionRef']==owner.m['decisionRefs'].get('outcome') and adopted.get('status')=='ACTIVE',
              '/outcomeRef','current active adoption')
        decision=owner._saved_decision(adopted['decisionRef'])
        check(subject==owner.store.resolve(decision['subjectRef']) and value==adopted['content'],
              '/outcomeRef','reaffirm the exact adopted subject')
        refs=_saved_basis(owner,adopted,decision,subject)
    else:
        for ref in refs:
            owner.require_record(ref,'/documents/outcome',binding=True)
    result = dict(origin=origin['type'], materialRefs=refs)
    if origin['type'] == 'direct':
        return result
    from .project_work_domain import matrix_state
    state = matrix_state(owner)
    check(state is not None and (refresh or origin['matrixRef'] == owner.m['domainRefs'].get('matrix')),
          '/documents/outcome/origin/matrixRef', 'current adopted Matrix', 'BASIS_REVISION_REQUIRED')
    if 'matrix' in subject['documents'] and not refresh:
        supplied = owner.document_content(subject['documents']['matrix'])
        if isinstance(supplied, str):
            supplied = ds.decode(supplied.encode('utf-8'))
        candidates = (state['source'], state['source']['content'])
        check(supplied in candidates, '/documents/matrix', 'same adopted Matrix as origin.matrixRef')
    cells = []
    for ref in [origin['lead'], *origin['supporting']]:
        current = cell_ref(state, ref['key'])
        fields = ('key', 'cellId', 'semanticRevision', 'activationId') if refresh else tuple(current)
        check(all(ref[k] == current[k] for k in fields), '/documents/outcome/origin',
              'unchanged active selected Cell; replace the proposal when its meaning changes', 'BASIS_REVISION_REQUIRED')
        cells.append(current)
    result.update(matrixRef=owner.m['domainRefs']['matrix'], assessmentRef=owner.m['domainRefs']['assessment'],
                  definitionDigest=ds.digest(state['source']), bindingRevision=state['assessments']['bindingRevision'], cells=cells)
    return result


def prepare(owner, subject):
    value = content(owner, subject)
    return dict(content=value, acceptedBasis=basis(owner, value, subject))


def status(owner):
    # Owner is operation-local. Key changes if this operation changes a domain.
    cache = getattr(owner, '_outcome_status_cache', {})
    key = ds.digest(dict(domains=owner.m['domainRefs'], decision=owner.m['decisionRefs'].get('outcome')))
    if key in cache:
        return copy.deepcopy(cache[key])
    result = dict(approvalRecorded=False, lifecycle='NONE', basisState='UNAVAILABLE',
                  contentState='preserved-unstructured', current=False, reasons=[])
    ref = owner.m['domainRefs'].get('outcome')
    if ref:
        try:
            body = owner.store.resolve(ref)
            decision = owner.store.resolve(body['decisionRef'])
            result.update(outcomeRef=ref, decisionRef=body['decisionRef'], subjectRef=decision['subjectRef'],
                          approvalRecorded=bool(decision.get('operatorConfirmed')), lifecycle=body.get('status', 'ACTIVE'),
                          content=body['content'], parentRef=body.get('parentRef'))
            structured = body.get('format') == 2 and isinstance(body['content'], dict)
            result['contentState'] = 'structured' if structured else 'preserved-unstructured'
            if not structured:
                result['reasons'].append('採用済み本文（4項目の構造は未記録）')
            else:
                decision=owner._saved_decision(body['decisionRef'])
                subject=owner.store.resolve(decision['subjectRef'])
                accepted = body['acceptedBasis']
                current = body['decisionRef'] == owner.m['decisionRefs'].get('outcome')
                if accepted['origin'] == 'matrix':
                    from .project_work_domain import matrix_state
                    state = matrix_state(owner)
                    current = bool(current and state and accepted['definitionDigest'] == ds.digest(state['source'])
                                   and accepted['bindingRevision'] == state['assessments']['bindingRevision'])
                    if current:
                        current = all(r == cell_ref(state, r['key']) for r in accepted['cells'])
                _saved_basis(owner,body,decision,subject)
                result['basisState'] = 'CURRENT' if current else 'REVIEW_REQUIRED'
                if result['basisState'] != 'CURRENT':
                    result['reasons'].append('選定したCell・定義・明示した根拠の再確認が必要です')
                result['current'] = bool(result['approvalRecorded'] and result['lifecycle'] == 'ACTIVE'
                                         and result['basisState'] == 'CURRENT')
        except ds.DraftError as exc:
            from .project_work_store import IntegrityError, RecordUnavailable
            if isinstance(exc,(IntegrityError,RecordUnavailable)):raise
            result.update(basisState='UNAVAILABLE', current=False)
            result['reasons'].append(getattr(exc, 'code', 'OUTCOME_UNAVAILABLE'))
            if getattr(exc,'reference_issues',None):
                from .project_work import READ_CONTRACT
                result.update(readContract=READ_CONTRACT,issues=exc.reference_issues)
    cache[key] = copy.deepcopy(result)
    owner._outcome_status_cache = cache
    return result
