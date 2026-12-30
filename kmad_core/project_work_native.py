"""Native-only decisions. No common MCP operation dispatches this module."""
import copy
from . import draft_store as ds
from .project_document import locked
from .project_work import Owner, uid, now, check, transaction, REVIEW_CONTRACT_VERSION, READ_CONTRACT
from .project_source_scan import effect_guard
from . import project_plan_agreement as agreement


def preview(owner, subject):
    result=owner.clearance(subject)
    body=owner.store.resolve(subject)
    registry=owner.registry.load()[0] if owner.registry else None
    token=dict(readContract=READ_CONTRACT,reviewContractVersion=REVIEW_CONTRACT_VERSION,conditionsDigest=ds.digest(body['conditions']),subjectRef=subject,basis=body['basis'],evaluationRefs=result['evaluationRefs'],
        conditions=body['conditions'],registryRevision=registry['revision'] if registry else None,
        operatorResults=owner.operator_results,
        dependencies=[owner.dependency(r,purpose='record') for r in [*body['adoptedMaterials'],*[v['ref'] for v in body['documents'].values()]]])
    if 'changeImpact' in result:
        # Candidate hints outside the reviewed comparison are not decision inputs.
        result['changeImpact'].pop('candidateComparisonRefs',None)
        token['changeImpact']=result['changeImpact']
    if body['stage']=='plan' and agreement.fixed(owner).get('subjectRef')!=subject:
        candidate = agreement.current_binding(owner, subject, body, texts=True)
        # The preview binds only immutable refs and their state. The existing
        # paged detail read carries the bodies to the confirmation window.
        token['planAgreement'] = {k: v for k, v in candidate.items() if k not in ('agreementText', 'reflectionText')}
        result['planAgreement'] = token['planAgreement']
        if candidate['state']!='current':
            result['clearance'] = False
            if not any(i['path']=='/planAgreement' for i in result['issues']):
                actor, message = agreement.RECOVERY[candidate['state']]
                result['issues'].append(dict(path='/planAgreement', state=candidate['state'], message=message, nextActor=actor))
    return dict(result,readContract=READ_CONTRACT,reviewContractVersion=REVIEW_CONTRACT_VERSION,conditionsDigest=token['conditionsDigest'],subjectRef=subject,stage=body['stage'],previewDigest=ds.digest(token))


@effect_guard
def confirm(owner, prior, operation_id):
    receipt=owner.store.operation(operation_id)
    if receipt['state']=='committed':
        check(receipt['receipt']['inputDigest']==ds.digest(prior),'/operationId','same native decision','OPERATION_CONFLICT')
        return receipt['receipt']['result']
    with transaction(owner,operation_id,receipt['receipt']):return _confirm(owner,prior,operation_id)

def _confirm(owner, prior, operation_id):
    current=preview(owner,prior['subjectRef'])
    check(current==prior and current['clearance'],'/previewDigest','unchanged eligible native preview','NATIVE_PREVIEW_STALE')
    subject=owner.store.resolve(prior['subjectRef']);stage=subject['stage']
    check(not owner.decision_status(prior['subjectRef'])['approvedCurrent'],'/subjectRef','subject not already approved','ALREADY_APPROVED')
    operator_refs=[]
    for result in owner.operator_results:
        operator_refs.append(owner.store.record('material',dict(id=uid(),revision=1,content=result,
            sourceClass='operator-result',provenance=dict(role='operator'),createdAt=now())))
    body=dict(reviewContractVersion=REVIEW_CONTRACT_VERSION,id=uid(),revision=1,subjectRef=prior['subjectRef'],stage=stage,basis=subject['basis'],
        evaluationRefs=prior['evaluationRefs'],conditions=subject['conditions'],contributors=subject['contributors'],
        action=('replace' if owner.m['domainRefs'].get('outcome') else 'establish') if stage=='outcome' else 'approve',
        previousDecisionRef=owner.m['decisionRefs'].get(stage),previousDomainRef=owner.m['domainRefs'].get('outcome') if stage=='outcome' else None,
        operatorConfirmed=True,operatorResults=owner.operator_results,operatorResultRefs=operator_refs,
        conditionResults=copy.deepcopy(prior['conditionResults']),createdAt=now(),previewDigest=prior['previewDigest'])
    if stage=='plan':
        confirmed = prior.get('planAgreement')
        check(confirmed and confirmed['state']=='current','/planAgreement','current Plan agreement','BASIS_REQUIRED')
        body['planAgreement'] = {name: confirmed[name] for name in ('bindingRef', 'agreementRef', 'discussedSubjectRef', 'subjectRef')}
    for result,material in zip(owner.operator_results,operator_refs):
        for row in body['conditionResults']:
            if row['result']['conditionId']==result['conditionId']:row['result'].setdefault('evidenceRefs',[]).append(material)
    ref=owner.store.record('decision',body);owner.m['decisionRefs'][stage]=ref
    value=copy.deepcopy(owner.d.document)
    if stage in ('matrix-revision','assessment','outcome','feedback'):
        from .project_work_domain import apply
        apply(owner,stage,subject,ref,value)
    def recheck():
        fresh=Owner(owner.d,None,owner.registry,owner.session);fresh.operator_results=owner.operator_results
        check(preview(fresh,prior['subjectRef'])==prior,'/previewDigest','unchanged native basis at publication','NATIVE_PREVIEW_STALE')
    return owner.store.commit(operation_id,dict(role='operator'),ds.digest(prior),dict(decisionRef=ref),document=value,before_publish=recheck)


def action(host, op, args):
    with host.registry.lock(),locked(host.session.lockpath):
        state,_=host.session.load();d=host.session.document(state)
        with d._locked():
            d._load();host.session.check(state,d)
            owner=Owner(d,None,host.registry,host.session)
            ds.need(d.document['schemaVersion']==4,'CONTRACT_UPGRADE_REQUIRED')
            if op=='work-list':
                ds.exact(args,('operation','query'))
                check(args['operation'] in ('history_read','history_diff','work_read','message_read','submission_read'),'/operation','read operation')
                from .project_protocol import validate_shape
                from .project_work_schema import inputs
                validate_shape(dict(expected={},**args['query']), inputs(dict(type='object',additionalProperties=False))[args['operation']])
                return bounded(dict(ok=True,record=owner.read(args['operation'],args['query'])),args['query'].get('readPage'))
            if op=='outcome-lifecycle-preview':
                ds.exact(args,('action','outcomeRef'))
                p=lifecycle_preview(owner,args);p['operationId']=uid()
                host.common_preview=p;host.common_operator_results=[]
                return dict(ok=True,preview=p)
            if op=='work-read':
                ds.exact(args,('ref',)+tuple(k for k in ('readPage','view') if k in args))
                check('view' not in args or args['view']=='snapshot','/view','snapshot or omitted')
                snapshot=args.get('view')=='snapshot'
                value=(dict(ref=args['ref'],body=owner.store.resolve(args['ref']),view='snapshot')
                       if snapshot else dict(owner.read('history_read',args),view='live'))
                body=value['body'];documents={}
                if not snapshot:value['readRevision']=owner.d.document['documentRevision']
                if args['ref']['kind']=='work':
                    for field in ('reportedResults','confirmedResults'):
                        value[field]=copy.deepcopy(body.get(field,[]))
                        for row in value[field]:
                            if row.get('reason'):row['reasonText']=owner.document_content(row['reason'])
                for name,content in body.get('documents',{}).items():documents[name]=owner.document_content(content)
                if not snapshot and body.get('stage')=='plan' and args['ref']['kind']=='subject' and not value.get('approvalRecorded'):
                    value['planAgreement']=agreement.current_binding(owner,args['ref'],body,texts=True)
                value['detailText']={}
                if body.get('conditionDefinitionReview',{}).get('reason'):
                    value['detailText']['conditionDefinitionReview.reason']=owner.document_content(body['conditionDefinitionReview']['reason'])
                for name in ('reviewScope','limits','nonContribution'):
                    if body.get(name):value['detailText'][name]=owner.document_content(body[name])
                if body.get('priorDisposition'):
                    value['detailText']['priorDisposition']=dict(body['priorDisposition'],explanation=owner.document_content(body['priorDisposition']['explanation']))
                if body.get('answer'):value['answerText']=owner.document_content(body['answer'])
                value['conditionText']=[]
                for c in body.get('conditions',[]):
                    item=dict(c,text=owner.document_content(c['requirement']))
                    if c.get('applicability',{}).get('reason'):
                        item['applicability']=dict(c['applicability'],reasonText=owner.document_content(c['applicability']['reason']))
                    value['conditionText'].append(item)
                value['conditionResults']=body.get('conditionResults',[]) if snapshot else value.get('conditionResults',body.get('conditionResults',[]))
                value['conditionResultsSource']='saved-record' if snapshot else value.get('conditionResultsSource','live-clearance')
                value['conditionResults']=copy.deepcopy(value['conditionResults'])
                for row in value['conditionResults']:
                    result=row.get('result') if isinstance(row.get('result'),dict) else row
                    if result.get('reason'):result['reasonText']=owner.document_content(result['reason'])
                if snapshot and args['ref']['kind']=='subject':
                    from .project_work import rule_set
                    rules=rule_set()
                    value['evaluationRefs']=[ref for kind in ('a-check','b-check','independent-review','strategy-feedback') if (ref:=owner.latest(args['ref'],kind))]
                    value['evaluationMeaning']='Saved evaluations of this exact subject; an adopted decision uses its own fixed evaluationRefs.'
                    if body.get('ruleSetRef')==ds.digest(rules):value['ruleSet']=rules
                    else:value['ruleSetUnavailable']=body.get('ruleSetRef')
                value['judgmentText']=owner.document_content(body['judgment']) if body.get('judgment') else None
                value['ruleText']=[dict(ruleId=r['ruleId'],verdict=r['verdict'],reason=owner.document_content(r['reason'])) for r in body.get('ruleResults',[])]
                if 'content' in body and isinstance(body['content'],dict) and ('text' in body['content'] or 'ref' in body['content']):value['displayContent']=owner.document_content(body['content'])
                return bounded(dict(ok=True,record=value,documents=documents),args.get('readPage'))
            if op=='work-preview':
                ds.exact(args,('subjectRef','operatorResults'))
                from .project_protocol import validate_shape
                from .project_work_schema import RESULT,array
                validate_shape(args['operatorResults'],array(RESULT))
                owner.operator_results=copy.deepcopy(args['operatorResults'])
                p=preview(owner,args['subjectRef']);p['operationId']=uid()
                host.common_preview=p
                host.common_operator_results=owner.operator_results
                registry=host.registry.load()[0]
                context=dict(documentPath=state['documentPath'],expected=host.session.expected(state,d),
                    authorization=dict(installationId=registry['installationId'] if registry else None,
                                       revision=registry['revision'] if registry else 0),
                    workData=dict(presentation=dict(outcome=dict(outcomeRef=owner.m['domainRefs'].get('outcome')))))
                if p['stage']=='plan' and p.get('planAgreement',{}).get('state')=='current':
                    context['planAgreement']=agreement.current_binding(owner,args['subjectRef'],
                        owner.store.resolve(args['subjectRef']),texts=True)
                return dict(ok=True,preview=p,confirmation=context)
            check(op in ('work-confirm','outcome-lifecycle-confirm'),'/operation','private confirmation')
            ds.exact(args,('operationId','previewDigest'))
            p=getattr(host,'common_preview',None)
            ds.need(p and args['operationId']==p['operationId'] and args['previewDigest']==p['previewDigest'],'NATIVE_PREVIEW_STALE')
            prior={k:v for k,v in p.items() if k!='operationId'}
            owner.operator_results=host.common_operator_results
            check(('action' in prior)==(op=='outcome-lifecycle-confirm'),'/operation','matching preview kind')
            result=(lifecycle_confirm if op=='outcome-lifecycle-confirm' else confirm)(owner,prior,args['operationId']);host.common_preview=None
            return dict(ok=True,**result)


def lifecycle_preview(owner, args):
    check(args['action'] in ('reaffirm','cancel'),'/action','reaffirm or cancel')
    ref=args['outcomeRef']
    check(ref==owner.m['domainRefs'].get('outcome'),'/outcomeRef','current Outcome','NATIVE_PREVIEW_STALE')
    body=owner.store.resolve(ref);decision=owner.store.resolve(body['decisionRef'])
    check(body.get('status','ACTIVE')=='ACTIVE' and body['decisionRef']==owner.m['decisionRefs'].get('outcome'),'/outcomeRef','active adopted Outcome')
    subject=owner.store.resolve(decision['subjectRef'])
    accepted=body.get('acceptedBasis')
    if args['action']=='reaffirm':
        check(body.get('format')==2 and isinstance(body['content'],dict),'/outcomeRef','structured Outcome; replacement required')
        from .project_work_outcome import basis
        accepted=basis(owner,body['content'],subject,refresh=True)
    registry=owner.registry.load()[0] if owner.registry else None
    token=dict(readContract=READ_CONTRACT,action=args['action'],outcomeRef=ref,decisionRef=body['decisionRef'],subjectRef=decision['subjectRef'],
        acceptedBasis=accepted,previousBasis=body.get('acceptedBasis'),content=body['content'],
        registryRevision=registry['revision'] if registry else None,
        session=owner.session.load()[0] if owner.session else None)
    return dict(token,clearance=True,previewDigest=ds.digest(token))


@effect_guard
def lifecycle_confirm(owner, prior, operation_id):
    receipt=owner.store.operation(operation_id)
    if receipt['state']=='committed':
        check(receipt['receipt']['inputDigest']==ds.digest(prior),'/operationId','same native decision','OPERATION_CONFLICT')
        return receipt['receipt']['result']
    with transaction(owner,operation_id,receipt['receipt']):
        args={k:prior[k] for k in ('action','outcomeRef')}
        check(lifecycle_preview(owner,args)==prior,'/previewDigest','unchanged lifecycle preview','NATIVE_PREVIEW_STALE')
        old=owner.store.resolve(prior['outcomeRef']);original=owner.store.resolve(old['decisionRef'])
        decision=dict(original,id=uid(),revision=1,action=prior['action'],previousDecisionRef=old['decisionRef'],
            previousDomainRef=prior['outcomeRef'],acceptedBasis=prior['acceptedBasis'],createdAt=now(),
            previewDigest=prior['previewDigest'],evaluationMeaning='Original adoption evaluations; no new independent review asserted')
        decision_ref=owner.store.record('decision',decision)
        value=dict(old,revision=old['revision']+1,status='CANCELLED' if prior['action']=='cancel' else 'ACTIVE',
            decisionRef=decision_ref,parentRef=prior['outcomeRef'],updatedAt=now())
        if prior['action']=='reaffirm':value['acceptedBasis']=prior['acceptedBasis']
        outcome_ref=owner.store.record('outcome',value)
        owner.m['domainRefs']['outcome']=outcome_ref;owner.m['decisionRefs']['outcome']=decision_ref
        def recheck():
            fresh=Owner(owner.d,None,owner.registry,owner.session)
            check(lifecycle_preview(fresh,args)==prior,'/previewDigest','unchanged lifecycle basis at publication','NATIVE_PREVIEW_STALE')
        return owner.store.commit(operation_id,dict(role='operator'),ds.digest(prior),
            dict(outcomeRef=outcome_ref,decisionRef=decision_ref),before_publish=recheck)


def bounded(value, options=None):
    if options is not None or len(ds.encode(value))>256*1024:
        from .project_plan_read import page
        return dict(ok=True,**page(value,options or dict(offset=0)))
    return value
