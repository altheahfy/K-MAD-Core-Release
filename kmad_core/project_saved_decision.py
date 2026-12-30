"""Validate immutable native decisions, separately from new-operation clearance.

No registry or old filesystem locator is an authority for a saved judgment.
Every record is loaded by its existing owner and tied to its published receipt.
"""
from . import draft_store as ds
from .plan_governance import digest


def receipt(control, ref, record, multiple=False):
    ds.need(record['writer']=='Operator/native','DECISION_RECORD_INVALID')
    matches=[r for r in control['operations'].values() if
             (ref in r.get('resultRefs',[]) if multiple else r.get('resultRef')==ref)]
    ds.need(len(matches)==1 and matches[0]['writer']=='Operator/native','DECISION_RECEIPT_MISSING')
    return matches[0]


def operator_results(confirmation,fulfillment,conditions,stage):
    """Saved native results must still describe their exact fixed conditions."""
    byid={row['testId']:row for row in conditions};ids=confirmation['testIds'];rows=confirmation['results']
    ds.need(ids==sorted(set(ids)) and sorted(row['testId'] for row in rows)==ids and
            fulfillment['operatorResults']==rows,'DECISION_RECORD_INVALID')
    for row in rows:
        condition=byid.get(row['testId'])
        ds.need(condition and condition['performer']=='operator' and condition['due']==stage and
                row['result']=='PASS' and row['conditionDigest']==condition['conditionDigest'],'DECISION_RECORD_INVALID')


def plan(d, c, fixed, *, applicable=True, cache=None):
    from . import project_execution as p
    ref=next((r for r in c['records']['fix'] if p.load(d,r,cache=cache)==fixed),None)
    ds.need(ref is not None,'PLAN_REFERENCE_MISMATCH');receipt(c,ref,fixed)
    x=fixed['content'];req=x['request'];proposal=x['proposal'];evaluation=x['evaluation']
    ds.need(req['proposalRef'] in c['records']['proposal'] and p.load(d,req['proposalRef'],cache=cache)==proposal,
            'PLAN_REFERENCE_MISMATCH')
    er=next((r for r in c['records']['evaluation'] if r['id']==evaluation['id'] and r['revision']==evaluation['revision']),None)
    ds.need(er and p.load(d,er,cache=cache)==evaluation and evaluation['subject']==req['proposalRef'] and
            evaluation['content']['requestDigest']==req['requestDigest'] and req['material']==proposal and
            proposal['subject']==fixed['subject'] and x['decision']=='FIX_AS_IMPLEMENTATION_BASIS', 'PLAN_REFERENCE_MISMATCH')
    ds.need(c['operations'].get(x['operationId'],{}).get('resultRef')==ref,'DECISION_RECEIPT_MISSING')
    if applicable:
        ds.need(c['fixedRef']==ref and req['proposalRef'] not in c['withdrawn'] and fixed['subject']==p.authority(d,cache=cache),'PLAN_BASIS_STALE')
    return req


def design(d, c, ref=None, *, applicable=True, cache=None):
    from . import project_design as owner, project_execution as p
    ref=ref or c['approved'];a=owner.read(d,c,ref,'approval',cache=cache);x=a['content'];r=receipt(c,ref,a)
    material={k:v for k,v in x.items() if k not in ('previewDigest','operationId')}
    ds.need(digest(material)==x['previewDigest']==r['inputDigest'] and c['operations'].get(x['operationId'])==r,'DECISION_RECORD_INVALID')
    prop=owner.read(d,c,x['proposalRef'],'proposal',cache=cache)['content']
    evaluation=owner.read(d,c,x['evaluationRef'],'evaluation',cache=cache)['content']
    ds.need(evaluation['proposalRef']==x['proposalRef'] and evaluation['response']['requestDigest']==x['requestDigest'] and
            prop['effectiveDigest']==x['effectiveDigest'] and x['identity']==p.identity(d),'DESIGN_REFERENCE_MISMATCH')
    pc=p.state(d,cache=cache);fixed=p.load(d,prop['fixedPlanRef'],cache=cache)
    plan(d,pc,fixed,applicable=applicable,cache=cache)
    if applicable:ds.need(c['approved']==ref and x['proposalRef'] not in c['withdrawn'] and prop['outcome']==p.authority(d,cache=cache),'DESIGN_BASIS_STALE')
    return x


def implementation(d,c,rid,registry=None,*,pair=None,applicable=True,cache=None):
    from . import project_implementation as owner,project_design as de
    pair=pair or c['decisions'].get(rid);ds.need(pair,'IMPLEMENTATION_NOT_APPROVED')
    a=owner.read(d,c,pair['approvalRef'],'approval',cache=cache)
    n=owner.read(d,c,pair['admissionRef'],'admission',cache=cache)
    r=receipt(c,pair['approvalRef'],a,True);receipt(c,pair['admissionRef'],n,True)
    x=a['content'];y=n['content'];claim=owner.read(d,c,x['claimRef'],'claim',cache=cache)['content']
    evaluation=owner.read(d,c,x['evaluationRef'],'evaluation',cache=cache)['content']
    ds.need(r['resultRefs']==[pair['admissionRef'],pair['approvalRef']] and x['admissionRef']==pair['admissionRef'] and
            all(x[k]==y[k] for k in ('basis','claimRef','evaluationRef','operatorConfirmation','verificationFulfillment')) and
            evaluation['claimRef']==x['claimRef'] and claim['basis']==x['basis'] and claim['basisDigest']==digest(x['basis']), 'IMPLEMENTATION_REFERENCE_MISMATCH')
    confirmation=x['operatorConfirmation'];conditions=claim['verificationConditions']
    ds.need(confirmation['version']==3 and confirmation['confirmed'] is True and confirmation['claimRef']==x['claimRef'] and
            confirmation['evaluationRef']==x['evaluationRef'] and confirmation['basisDigest']==digest(x['basis']) and
            confirmation['operatorCheckDigest']==digest(owner.operator_items(claim,conditions,'implementation')), 'IMPLEMENTATION_REFERENCE_MISMATCH')
    operator_results(confirmation,x['verificationFulfillment'],conditions,'implementation')
    dc=de.state(d,cache=cache);approved=design(d,dc,x['basis']['designApprovalRef'],applicable=applicable,cache=cache)
    binding=de.read(d,dc,x['basis']['bindingRef'],'binding',cache=cache)['content']
    ds.need(binding['approvedRef']==x['basis']['designApprovalRef'] and binding['proposalRef']==approved['proposalRef'] and
            binding['effectiveDigest']==approved['effectiveDigest'],'IMPLEMENTATION_BASIS_STALE')
    if applicable:
        ds.need(c['heads'].get(rid)==x['claimRef'] and x['claimRef'] not in c['withdrawn'] and
                dc['rounds'].get(rid)==x['basis']['bindingRef'] and x['basis']==owner.basis(d,rid,registry,cache=cache)[0], 'IMPLEMENTATION_BASIS_STALE')
    return x


def completion(d,c,ref,*,cache=None):
    from . import project_completion as owner,project_implementation as impl
    record=owner.read(d,c,ref,'decision',cache=cache);x=record['content'];receipt(c,ref,record,True)
    subject=x['subject'];b=owner.read(d,c,x['bcheckRef'],'bcheck',cache=cache)['content']
    e=owner.read(d,c,x['evaluationRef'],'evaluation',cache=cache)['content']
    ds.need(digest(subject)==x['subjectDigest']==b['subjectDigest']==e['subjectDigest'] and b['subject']==subject and
            e['bcheckRef']==x['bcheckRef'] and e['evidenceFingerprint']==x['evidenceFingerprint'] and
            digest(dict(request=e['response']['requestDigest'],evaluationRef=x['evaluationRef'],evidenceFingerprint=x['evidenceFingerprint']))==x['clearanceDigest'], 'COMPLETION_REFERENCE_MISMATCH')
    confirmation=x['operatorConfirmation']
    ds.need(confirmation['version']==2 and confirmation['source']=='Operator/native' and confirmation['confirmed'] is True and confirmation['subjectDigest']==x['subjectDigest'] and
            confirmation['bcheckRef']==x['bcheckRef'] and confirmation['evaluationRef']==x['evaluationRef'] and
            c['operations'].get(x['operationId'],{}).get('resultRefs')==[ref],'DECISION_RECORD_INVALID')
    ic=impl.state(d,cache=cache)
    approved=implementation(d,ic,subject['roundId'],pair=dict(admissionRef=subject['implementationAdmissionRef'],approvalRef=subject['implementationApprovalRef']),applicable=False,cache=cache)
    claim=impl.read(d,ic,approved['claimRef'],'claim',cache=cache)['content'];conditions=claim['verificationConditions']
    ds.need(confirmation['operatorCheckDigest']==digest(impl.operator_items(claim,conditions,'completion')),'DECISION_RECORD_INVALID')
    operator_results(confirmation,x['verificationFulfillment'],conditions,'completion')
    return x


def dependencies(facts):
    issues=[dict(ref=f['ref'],code=f.get('problem') or 'EVIDENCE_UNVERIFIED') for f in facts if not f.get('available')]
    if not issues:return dict(state='same',issues=[])
    codes=[x['code'] for x in issues]
    state='changed' if any('STALE' in c or 'CHANGED' in c for c in codes) else 'unverified' if any('UNVERIFIED' in c or 'CONFIRMATION' in c for c in codes) else 'unavailable'
    return dict(state=state,issues=issues)
