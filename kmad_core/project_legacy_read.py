"""Read and preserve old bytes without invoking a live stage owner."""
import copy
import hashlib
import base64
from . import draft_store as ds
from .project_document import safe_path


def snapshot(d):
    rows=[]
    if d.data.exists():
        ds.safe_root(d.data)
        for path in sorted(d.data.rglob('*')):
            if path.is_dir():ds.safe_root(path);continue
            rel=path.relative_to(d.data).as_posix()
            if rel.startswith('revision/common/') or rel.endswith(('.lock','.tmp','.prior')):continue
            safe_path(path)
            raw=path.read_bytes()
            ds.need(len(raw)<=16*1024*1024,'SIZE_LIMIT')
            rows.append(dict(path=rel,sha256=hashlib.sha256(raw).hexdigest(),bytes=len(raw)))
    return dict(documentSha256=hashlib.sha256(d._loaded_raw).hexdigest(),files=rows)


def upgrade(owner, args, cancelled=None,request_digest=None):
    from .project_work import transaction
    receipt=owner.store.operation(args['operationId'])
    digest=request_digest or ds.digest(dict(operation='project_upgrade',arguments=args))
    if receipt['receipt']:
        ds.need(receipt['receipt']['writer']==owner.writer and receipt['receipt']['inputDigest']==digest,'OPERATION_CONFLICT')
        if receipt['state']=='committed':return receipt['receipt']['result']
    ds.need(args['expected']['manifestRef']==owner.d.document.get('commonStateRef'),'STALE')
    with transaction(owner,args['operationId'],receipt['receipt']):return _upgrade(owner,args,cancelled,digest)

def _upgrade(owner,args,cancelled,input_digest):
    from .project_work import check, uid, now
    ds.need(owner.context.role=='author','ROLE_DENIED')
    d=owner.d
    if d.document['schemaVersion']==4:
        check(not args['payload'].get('classifications'),'/payload/classifications',
              'Already upgraded: reference the preserved sourceKey with work_save or message_send; do not repeat migration')
        return dict(migration=owner.m['migration'],alreadyUpgraded=True)
    before=snapshot(d);source=copy.deepcopy(d.document)
    refs=[];events={};by_path={}
    body=dict(id=uid(),revision=1,source=source,rawBase64=base64.b64encode(d._loaded_raw).decode(),rawSha256=before['documentSha256'],sourceClass='historical')
    original=owner.store.record('history',body);refs.append(original)
    for row in before['files']:
        raw=safe_path(d.data/row['path']).read_bytes()
        ds.need(hashlib.sha256(raw).hexdigest()==row['sha256'],'STALE')
        # Immutable history preserves original bytes, including JSON whitespace.
        ref=owner.store.record('history',dict(id=uid(),revision=1,sourcePath=row['path'],
            rawBase64=base64.b64encode(raw).decode(),rawSha256=row['sha256'],sourceClass='historical'))
        refs.append(ref)
        by_path[row['path']]=ref
        if row['path'].startswith('sharing/') and row['path'].endswith('.json'):
            item=ds.decode(raw,16*1024*1024)
            if isinstance(item,dict) and item.get('kind')=='kmad-handoff-event':
                from .project_handoff import validate_event
                validate_event(item)
                ds.need(item['projectId']==owner.store.project and item['documentId']==source['documentId'],'IDENTITY_MISMATCH')
                key=owner.store.project+':'+item['sharingId']+':'+item['taskId']
                events.setdefault(key,[]).append((item,ref,row['sha256']))
    owner.m['migration']=dict(source=before,originalRef=original,historyRefs=refs,
        mappings={},unclassified=[],operationId=args['operationId'])
    classifications={r['sourceKey']:r['classification'] for r in args['payload'].get('classifications',[])}
    ds.need(set(classifications)<=set(events),'UNKNOWN_SOURCE_KEY')
    for key,rows in events.items():
        rows.sort(key=lambda r:r[0]['revision'])
        ds.need(len(rows)<=4096,'SIZE_LIMIT')
        ds.need([r[0]['revision'] for r in rows]==list(range(1,len(rows)+1)),'HANDOFF_CORRUPT')
        for previous,current in zip(rows,rows[1:]):
            ds.need(current[0]['previousRef']==dict(eventId=previous[0]['eventId'],revision=previous[0]['revision'],sha256=previous[2]),'HANDOFF_CORRUPT')
        first=rows[0][0];last=rows[-1][0]
        classification=classifications.get(key,'work' if first['type'] in ('request','instruction') else 'unknown')
        if classification=='unknown':
            owner.m['migration']['unclassified'].append(dict(sourceKey=key,ref=rows[-1][1],responsibleRole='strategy'));continue
        if classification=='message':
            ref=owner.store.record('message',dict(id=uid(),revision=1,content=dict(ref=rows[-1][1]),
                writer=last['writer'],createdAt=last['createdAt'],sourceKey=key,sourceClass='historical'))
            owner.m['messageHeads'][ref['id']]=ref
        else:
            from .project_lineage import key as participant_key
            prior=None;history=[];wid=uid()
            states=dict(READY='pending',CLAIMED='accepted',COMPLETE='reported',BLOCKED='blocked',ACKNOWLEDGED='confirmed')
            previous_state=None
            for item,history_ref,_ in rows:
                body=dict(id=wid,revision=item['revision'],parentRef=prior,creator=first['from'],
                    assignee=participant_key(first['to']),confirmer=participant_key(first['from']),
                    title=first['payload']['title'],content=dict(ref=rows[0][1],selector='/rawBase64'),
                    state=states[item['status']],sourceKey=key,eventRefs=[prior] if prior else [],sourceHistoryRef=history_ref,
                    provenance=item['writer'],createdAt=first['createdAt'],updatedAt=item['createdAt'])
                # Keep the original readable request too; no later answer overwrites it.
                body['content']=dict(text=first['payload']['body'] or first['payload']['title'])
                if item['status']=='BLOCKED':body.update(previousState=previous_state,blockReason=dict(text=item['payload']['body'] or 'Legacy block'))
                if item['status'] in ('COMPLETE','ACKNOWLEDGED'):body['answer']=dict(text=item['payload']['body'] or item['payload']['title'])
                prior=owner.store.record('work',body);history.append(prior);previous_state=body['state']
            ref=prior;owner.m['workHeads'][ref['id']]=ref;owner.store.index_work(body)
        owner.m['migration']['mappings'][key]=ref
    # Adopted domain snapshots are copied as data, never validated by old current admission.
    state=source.get('revisionState',{})
    if not state and source.get('adoptionRef'):
        # Read the original values directly, without legacy current-admission.
        import uuid
        definition=ds.decode(safe_path(d.data/'definition.json').read_bytes(),16*1024*1024)
        assessments=ds.decode(safe_path(d.data/'state/assessments.json').read_bytes(),16*1024*1024)
        from .project_adapter import validate_source
        validate_source(definition)
        from .assessments import AssessmentCollection
        AssessmentCollection.from_dict(assessments).validate()
        ds.need(assessments['boundDefinitionDigest']==ds.digest(definition),'REFERENCE_MISMATCH')
        namespace=uuid.UUID(source['documentId'])
        from .project_revision import key
        ids={key(c):dict(id=str(uuid.uuid5(namespace,key(c))),semanticRevision=1,activationId=str(uuid.uuid5(namespace,'active:'+key(c))) if c['applies']=='YES' else None) for c in definition['content']['cells']}
        state=dict(source=definition,assessments=assessments,cellIdentities=ids,retiredAxisIds=dict(capabilities=[],processes=[]),projectId=owner.store.project,documentId=source['documentId'],definitionRevision=1)
    if state:
        for name,value in [('matrix',state.get('source')),('assessment',state.get('assessments'))]:
            if value:
                ref=owner.store.record(name,dict(id=uid(),revision=1,content=value,sourceClass='historical',sourceRef=original,
                    **(dict(state=state) if name=='matrix' else {})))
                owner.m['domainRefs'][name]=ref
    migrate_decisions(owner,source,state,original,by_path)
    v={k:copy.deepcopy(source[k]) for k in ('kind','documentId','documentRevision','workspace','origin','adoptionRef','participantHistory','targetCodeBinding') if k in source}
    v.update(schemaVersion=4,commonStateRef=None)
    result=dict(migration=owner.m['migration'],contractVersion=1)
    def recheck():
        ds.need(cancelled is None or not cancelled.is_set(),'CANCELLED')
        ds.need(snapshot(d)==before,'MIGRATION_SOURCE_CHANGED')
    return owner.store.commit(args['operationId'],owner.writer,input_digest,
                              result,document=v,before_publish=recheck)

def migrate_decisions(owner,source,state,original,by_path):
    """Exact saved decisions stay history; only matching old bases become heads."""
    from .project_work import uid
    from .project_lineage import key as participant_key
    def record(ref):
        path='revision/evidence/'+ref['digest']+'.json'
        ds.need(path in by_path,'COMMON_CONTENT_MISSING')
        raw=base64.b64decode(owner.store.resolve(by_path[path])['rawBase64'])
        ds.need(hashlib.sha256(raw).hexdigest()==ref['digest'],'REFERENCE_MISMATCH')
        value=ds.decode(raw,16*1024*1024)
        ds.need(value['id']==ref['id'] and value['revision']==ref['revision'],'REFERENCE_MISMATCH')
        return value,by_path[path]
    def decision(stage,content,history,legacy_ref,basis):
        contributors=[]
        control=source.get('execution' if stage=='plan' else stage,{})
        lineage=control.get('lineage',{})
        if isinstance(lineage,dict):contributors=lineage.get('contributors',[])
        conditions=[]
        for parent in basis.values():
            if parent:conditions.extend(owner.store.resolve(parent).get('conditions',[]))
        if stage=='plan':
            for row in content.get('content',{}).get('request',{}).get('verificationConditions',[]):
                # Translate only the saved definition, never a PASS/result or
                # the retired validation graph. Unknown meaning remains unknown.
                due={'plan-review':'plan','design-review':'design'}.get(row.get('due'),row.get('due','unknown'))
                if due not in ('plan','design','implementation','completion'):due='unknown'
                applies='applies' if row.get('applicability',{}).get('kind')=='required' else 'unknown'
                c=dict(conditionId='legacy:'+legacy_ref['id']+':'+row['testId'],requirement=dict(text=ds.encode(row).decode()),
                    applicability=dict(state=applies),due=due,assessor=row.get('performer','reviewer'),sourceRef=history,scope=dict(stage='plan'))
                mode=row.get('evidence',{}).get('kind')
                if mode in ('recorded-result','operator-use'):c['evidenceMode']=mode
                elif mode in ('host-current','independent-execution'):c['evidenceMode']='observed-result'
                c['conditionDigest']=ds.digest(c);conditions.append(c)
        ref=owner.store.record('decision',dict(id=uid(),revision=1,stage=stage,subjectRef=None,
            sourceClass='historical',sourceRef=history,legacyRef=legacy_ref,content=content,basis=basis,
            conditions=conditions,contributors=contributors,lineageUnknown=bool(lineage.get('unknown')),
            operatorConfirmed=True))
        owner.m['decisionRefs'][stage]=ref
        return ref
    outcome=state.get('decisions',{}).get('currentOutcome')
    if outcome:
        ref=owner.store.record('outcome',dict(id=uid(),revision=1,content=outcome,sourceRef=original,sourceClass='historical'))
        owner.m['domainRefs']['outcome']=ref
        if outcome['status']=='ACTIVE':decision('outcome',outcome,original,None,{})
    fixed=source.get('execution',{}).get('fixedRef')
    if fixed:
        value,history=record(fixed)
        decision('plan',value,history,fixed,{'outcome':owner.m['decisionRefs'].get('outcome')})
    approved=source.get('design',{}).get('approved')
    if approved:
        value,history=record(approved);proposal,_=record(value['content']['proposalRef'])
        basis=proposal['content'].get('basis',proposal.get('content',{}))
        if basis.get('fixedPlanRef')==fixed:
            decision('design',value,history,approved,{'plan':owner.m['decisionRefs'].get('plan')})
    for rid,pair in source.get('implementation',{}).get('decisions',{}).items():
        value,history=record(pair['approvalRef']);basis=value['content']['basis']
        if basis.get('fixedPlanRef')==fixed and basis.get('designApprovalRef')==approved and 'design' in owner.m['decisionRefs']:
            decision('implementation',value,history,pair['approvalRef'],{'design':owner.m['decisionRefs']['design']})
    # Keep the latest judgment lineage visible, but require a new common
    # submission and review. No legacy evaluation becomes a current PASS.
    for stage,control_name in (('plan','execution'),('design','design'),('implementation','implementation'),('completion','completion')):
        control=source.get(control_name,{})
        head=control.get('headRef')
        if not head:continue
        value,history=record(head)
        semantic=dict(projectId=owner.store.project,stage=stage,legacySubjectRef=head)
        subject=owner.store.record('subject',dict(id=uid(),revision=1,stage=stage,basis={},outcomeRef=owner.m['decisionRefs'].get('outcome'),
            documents=dict(legacy=dict(ref=history)),adoptedMaterials=[],conditions=[],contributors=control.get('lineage',{}).get('contributors',[]),
            ruleSetRef=ds.digest(__import__('kmad_core.project_work',fromlist=['rule_set']).rule_set()),legacyRequiresResubmission=True,lineageUnknown=bool(control.get('lineage',{}).get('unknown')),
            sourceRef=history,requiredPriorEvaluationRef=None),semantic=semantic)
        owner.m['subjectHeads'][stage]=subject
        candidates=control.get('records',{}).get('evaluation',[])
        if candidates:
            latest=candidates[-1];evaluation,ev_history=record(latest)
            prior=owner.store.record('evaluation',dict(id=uid(),revision=1,subjectRef=subject,evaluationKind='independent-review',
                verdict='UNKNOWN',judgment=dict(text='Legacy judgment requires explicit reuse/reassessment. Read the exact source record.'),
                sourceRef=ev_history,legacyRef=latest,legacyVerdict=evaluation.get('content',{}).get('verdict'),
                writer=evaluation['writer'],usableForClearance=False,requiredPriorEvaluationRef=None))
            owner.store.remember('evaluation-head',dict(subject=subject,kind='independent-review'),prior)
            owner.m['evaluationHeads'][stage+':independent-review']=prior
    # Legacy receipts keep their identifier and original effect. They never
    # manufacture a common decision or a second work item.
    for stage in ('execution','design','implementation','completion'):
        operations=source.get(stage,{}).get('operations',{})
        if not isinstance(operations,dict):continue
        for oid,result in operations.items():
            key=owner.store.operation_key(oid)
            receipt=dict(projectId=owner.store.project,operationId=oid,writer=dict(sourceClass='historical'),
                inputDigest=ds.digest(dict(stage=stage,legacy=result)),result=dict(historical=True,stage=stage,legacy=result,sourceRef=original))
            digest=owner.store.put('operations/'+key[:2],key+'.json',receipt)
            owner.m['operationIndexRef']=owner.store.index_put(owner.m['operationIndexRef'],key,digest)
