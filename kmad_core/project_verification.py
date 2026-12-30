"""Case conditions and evidence binding. No graph reconstruction or truth inference."""
import copy
from .plan_governance import digest
from .project_plan_validation import exact, require, reference
from .project_plan_structure import prose as text, identifier, array, ids

STAGES=('plan-review','design-review','implementation','completion')
PERFORMERS=('author','reviewer','operator')
KINDS=('recorded-result','host-current','independent-execution','operator-use')
RESULTS=('PASS','FAIL','NOT_RUN','UNKNOWN','NOT_APPLICABLE')


def decision_schema(ref):
    from .draft_protocol import obj
    s=dict(type='string',maxLength=1024*1024)
    return obj(dict(result=dict(enum=['applicable','not-applicable','unknown']),reason=s,
        evidenceRefs=dict(type='array',items=ref,maxItems=1024,uniqueItems=True)),['result','reason'])


def test_schema(ref, *, design=False):
    from .draft_protocol import obj
    s=dict(type='string',maxLength=1024*1024); ident=dict(type='string',minLength=1,maxLength=256)
    links=dict(type='array',items=ident,maxItems=1024,uniqueItems=True)
    return obj(dict(id=ident,text=s,passCondition=s,acIds=links,actionIds=links,due=dict(enum=list(STAGES)),
        performer=dict(enum=list(PERFORMERS)),applicability=dict(oneOf=[obj(dict(kind=dict(const='required'))),
        obj(dict(kind=dict(const='conditional'),condition=s)),obj(dict(kind=dict(const='optional'),reason=s)),
        obj(dict(kind=dict(const='unknown'),reason=s))]),
        evidence=obj(dict(kind=dict(enum=list(KINDS)),scope=s,environment=s),['kind'])))


def result_schema(ref, actual_ref=None):
    from .draft_protocol import obj
    return obj(dict(testId=dict(type='string',minLength=1,maxLength=256),result=dict(enum=list(RESULTS)),
        reason=dict(type='string',maxLength=1024*1024),evidenceRefs=dict(type='array',items=ref,maxItems=1024,uniqueItems=True),
        actualRef=actual_ref or ref,applicabilityDecision=decision_schema(ref)),['testId','result','reason'])


def evidence_schema(ref):
    from .draft_protocol import obj
    s=dict(type='string',maxLength=1024*1024)
    return obj(dict(targetRef=ref,conclusion=dict(enum=['verified','unverified','unavailable']),reason=s,
        sourceRefs=dict(type='array',items=ref,maxItems=1024,uniqueItems=True),
        use=dict(enum=['support','context','counterexample']),limitations=s),['targetRef','conclusion','reason'])


def applicability_decision(value,path,validate_ref=None):
    exact(value,('result','reason'),path,('evidenceRefs',))
    require(value['result'] in ('applicable','not-applicable','unknown'),path+'/result','enum','applicability decision')
    text(value['reason'],path+'/reason');array(value.get('evidenceRefs',[]),path+'/evidenceRefs')
    if validate_ref:
        for i,r in enumerate(value.get('evidenceRefs',[])):reference(r,f'{path}/evidenceRefs/{i}',validate_ref,'observation')
    return copy.deepcopy(value)


def normalize_conditions(graph, *, design=False, validate_ref=None):
    require(graph.get('contractVersion')==5,'/payload/structure/contractVersion','version','5','PLAN_STRUCTURE_UPGRADE_REQUIRED')
    ac={a['id'] for a in graph['acceptanceCriteria']}; actions={a['id'] for a in graph['actions']}
    result=[];seen=set();array(graph['tests'],'/payload/structure/tests')
    for i,t in enumerate(graph['tests']):
        p=f'/payload/structure/tests/{i}'
        exact(t,('id','text','passCondition','acIds','actionIds','due','performer','applicability','evidence'),p)
        identifier(t['id'],p+'/id');require(t['id'] not in seen,p+'/id','unique','distinct test ID');seen.add(t['id'])
        for k in ('text','passCondition'):text(t[k],p+'/'+k)
        ids(t['acIds'],ac,p+'/acIds');ids(t['actionIds'],actions,p+'/actionIds')
        require(t['due'] in STAGES,p+'/due','enum','verification stage')
        require(t['performer'] in PERFORMERS,p+'/performer','enum','verification performer')
        e=t['evidence'];exact(e,('kind',),p+'/evidence',('scope','environment'))
        allowed=dict(author=('recorded-result','host-current'),reviewer=('independent-execution','host-current'),operator=('operator-use',))
        require(e['kind'] in allowed[t['performer']],p+'/evidence/kind','performerEvidence','evidence consistent with performer')
        for k in ('scope','environment'):
            if k in e:text(e[k],p+'/evidence/'+k)
        a=t['applicability'];require(type(a) is dict,p+'/applicability','shape','tagged applicability')
        k=a.get('kind');require(k in ('required','conditional','optional','unknown'),p+'/applicability/kind','enum','applicability')
        extra=() if k=='required' else ('condition',) if k=='conditional' else ('reason',)
        exact(a,('kind',*extra),p+'/applicability')
        for key in extra:text(a[key],p+'/applicability/'+key)
        row=dict(testId=t['id'],text=t['text'],passCondition=t['passCondition'],due=t['due'],performer=t['performer'],
            evidence=copy.deepcopy(e),applicability=copy.deepcopy(a),derivedAcIds=sorted(t['acIds']),actionIds=sorted(t['actionIds']))
        row['conditionDigest']=digest(row);result.append(row)
    return sorted(result,key=lambda r:r['testId'])


def design_conditions(fixed,details,validate_ref=None):
    array(details,'/payload/effective/verificationDetails');known={c['testId']:c for c in fixed};seen={}
    for i,row in enumerate(details):
        p=f'/payload/effective/verificationDetails/{i}'
        exact(row,('testId','method','scope'),p,('environment','applicabilityDecision'))
        require(row['testId'] in known and row['testId'] not in seen,p+'/testId','membership','unique fixed test ID')
        for k in ('method','scope','environment'):
            if k in row:text(row[k],p+'/'+k)
        if 'applicabilityDecision' in row:applicability_decision(row['applicabilityDecision'],p+'/applicabilityDecision',validate_ref)
        seen[row['testId']]=row
    return [dict(copy.deepcopy(c),verificationDetail=copy.deepcopy(seen[c['testId']])) if c['testId'] in seen else copy.deepcopy(c) for c in fixed]


def compare_conditions(fixed,proposed,*,test_ids=None):
    require({r['testId']:r['conditionDigest'] for r in fixed}=={r['testId']:r['conditionDigest'] for r in proposed},
        '/payload/effective/verificationDetails','fixedConditions','same fixed condition definitions','VERIFICATION_PLAN_CHANGE_REQUIRED')


def required_for_stage(condition,stage):
    require(stage in STAGES,'/stage','enum','verification stage')
    return STAGES.index(condition['due'])<=STAGES.index(stage)


def definition_evidence(value):
    return []  # canonical definitions are not execution evidence; use explicit references.


def check_results(conditions,rows,stage,*,actuals=(),actual_ref=None,validate_ref=None,allowed_refs=(),
                  inherited=(),evidence_facts=(),reviewer=None,author=None,operator_confirmation=None):
    array(rows,'/payload/verificationResults');known={c['testId']:c for c in conditions};bound={}
    actual={r.get('testId',r.get('id')):r for r in actuals};allowed={digest(r) for r in allowed_refs}
    facts={digest(f['ref']):f for f in evidence_facts}
    for i,row in enumerate(rows):
        p=f'/payload/verificationResults/{i}'
        exact(row,('testId','result','reason'),p,('evidenceRefs','actualRef','applicabilityDecision'))
        require(row['testId'] in known and row['testId'] not in bound,p+'/testId','membership','unique known test ID')
        require(row['result'] in RESULTS,p+'/result','enum','verification result');text(row['reason'],p+'/reason')
        item=copy.deepcopy(row);a=actual.get(row['testId'],{})
        item.setdefault('evidenceRefs',copy.deepcopy(a.get('evidenceRefs',[])) if known[row['testId']]['performer']=='author' else [])
        array(item['evidenceRefs'],p+'/evidenceRefs')
        for j,r in enumerate(item['evidenceRefs']):
            if validate_ref:reference(r,f'{p}/evidenceRefs/{j}',validate_ref)
            require(digest(r) in allowed,f'{p}/evidenceRefs/{j}','membership','available request reference')
        if item.get('actualRef') is not None:require(item['actualRef']==actual_ref,p+'/actualRef','exactActual','same request Actual','ACTUAL_REFERENCE_MISMATCH')
        if a and actual_ref and known[row['testId']]['performer']=='author':item.setdefault('actualRef',actual_ref)
        if 'applicabilityDecision' in item:applicability_decision(item['applicabilityDecision'],p+'/applicabilityDecision',validate_ref)
        item['conditionDigest']=known[row['testId']]['conditionDigest'];bound[row['testId']]=item
    inherited_ids=set()
    for row in inherited:
        k=row['testId']
        if k not in bound and k in known and row.get('conditionDigest')==known[k]['conditionDigest']:
            bound[k]=copy.deepcopy(row);inherited_ids.add(k)
            if STAGES.index(known[k]['due'])<STAGES.index(stage) and row['result'] in ('PASS','NOT_APPLICABLE'):
                bound[k]['savedStageResult']=True
    issues=[];pending=[]
    for c in conditions:
        if not required_for_stage(c,stage):continue
        k=c['testId'];row=bound.get(k);why=None
        if row is None:why='missing'
        elif row.get('savedStageResult') and k in inherited_ids:continue
        elif not row['reason'].strip():why='unexplained-result'
        elif c['applicability']['kind']=='unknown':why='unknown-applicability'
        else:
            a=actual.get(k,{})
            proposed=a.get('applicabilityDecision',c.get('verificationDetail',{}).get('applicabilityDecision'))
            decision=row.get('applicabilityDecision',proposed)
            if decision and proposed!=decision:why='author-applicability-basis-required'
            elif c['applicability']['kind']=='conditional' and (not decision or decision.get('result') not in ('applicable','not-applicable')):why='unknown-applicability'
            elif row['result']=='NOT_APPLICABLE':
                if c['applicability']['kind'] not in ('conditional','optional') or not decision or decision.get('result')!='not-applicable' or not decision.get('reason','').strip() or not decision.get('evidenceRefs'):why='unsupported-non-applicability'
                elif not all(facts.get(digest(r),{}).get('available') for r in decision['evidenceRefs']):why='unavailable-applicability-evidence'
            elif row['result']=='NOT_RUN' and c['applicability']['kind']=='optional':pass
            elif c['performer']=='operator':
                confirmed=operator_confirmation and k in operator_confirmation.get('testIds',[])
                if confirmed:pass
                elif c['due'] not in ('implementation','completion'):why='operator-stage-unavailable'
                elif row['result']=='NOT_RUN':why='operator-pending';pending.append(k)
                else:why='exact-operator-confirmation-required'
            elif row['result']!='PASS':why=row['result']
            elif not row['evidenceRefs']:why='missing-evidence'
            elif c['performer']=='author' and actual_ref and stage in ('implementation','completion') and k not in inherited_ids and not a:why='actual-required'
            elif c['performer']=='author' and a and a.get('result',{'passed':'PASS'}.get(a.get('outcome')))!='PASS':why='actual-not-passed'
            else:
                sources=[facts.get(digest(r)) for r in row['evidenceRefs']]
                if not all(s and s.get('available') for s in sources):why='unavailable-evidence'
                elif c['performer']=='author' and author and k not in inherited_ids and not any(s.get('writer')==author for s in sources):why='author-execution-required'
                elif c['evidence']['kind']=='independent-execution' and k not in inherited_ids:
                    if not any(s.get('writer')==reviewer and s.get('provenance')=='agent' and all(s.get(x) for x in ('method','claim','source','observedAt')) and (not c['evidence'].get('scope') or s.get('scope')==c['evidence']['scope']) and set(c['derivedAcIds'])<=set(s.get('acIds',[])) for s in sources):why='independent-execution-required'
                elif c['evidence']['kind']=='host-current':
                    if not any(s.get('provenance')=='host' and (s.get('files') or s.get('scan')) and (c['performer']!='reviewer' or k in inherited_ids or s.get('writer')==reviewer) for s in sources):why='current-host-observation-required'
        if why:issues.append(dict(testId=k,reason=why,path=f'/verificationConditions/{conditions.index(c)}'))
    return dict(stage=stage,results=[bound[k] for k in sorted(bound)],issues=issues,ready=not issues,
        pendingOperatorTests=pending,reviewReady=not any(r['reason']!='operator-pending' for r in issues))


def check_evidence(checks,facts,*,results=(),reviewer=None):
    array(checks,'/payload/evidenceChecks');indexed={digest(f['ref']):f for f in facts};seen=set();normalized=[];issues=[]
    used={digest(r) for row in results if row['result']=='PASS' and not row.get('savedStageResult') for r in row.get('evidenceRefs',[])}
    for i,row in enumerate(checks):
        p=f'/payload/evidenceChecks/{i}';exact(row,('targetRef','conclusion','reason'),p,('sourceRefs','use','limitations'))
        key=digest(row['targetRef']);require(key in indexed and key not in seen,p+'/targetRef','membership','distinct request evidence');seen.add(key)
        require(row['conclusion'] in ('verified','unverified','unavailable'),p+'/conclusion','enum','evidence conclusion')
        text(row['reason'],p+'/reason');item=copy.deepcopy(row);item.setdefault('sourceRefs',[]);item.setdefault('use','support')
        require(item['use'] in ('support','context','counterexample'),p+'/use','enum','evidence use');array(item['sourceRefs'],p+'/sourceRefs')
        for j,r in enumerate(item['sourceRefs']):require(digest(r) in indexed,f'{p}/sourceRefs/{j}','membership','request evidence')
        if key in used and (item['use']!='support' or item['conclusion']!='verified'):issues.append(dict(ref=row['targetRef'],reason='result-evidence-conflict',path=p))
        if item['use']=='support':
            used.add(key)
            if item['conclusion']!='verified' or not item['reason'].strip():issues.append(dict(ref=row['targetRef'],reason='unverified-support',path=p))
        normalized.append(item)
    for k,f in indexed.items():
        if (k in used or f.get('required')) and not f.get('available'):issues.append(dict(ref=f['ref'],reason='unavailable-evidence',path='/evidenceFacts'))
        if f.get('required') and any(digest(r['targetRef'])==k and r['use']!='support' for r in normalized):issues.append(dict(ref=f['ref'],reason='required-source-cannot-be-context',path='/evidenceChecks'))
    return dict(checks=normalized,issues=issues,ready=not issues)



def review_schema(stage, ref):
    from .draft_protocol import obj
    from .project_protocol import LINEAGE
    from .project_plan_structure import RULES
    s=dict(type='string',maxLength=1024*1024);ident=dict(type='string',minLength=1,maxLength=256)
    arr=lambda item:dict(type='array',items=item,maxItems=1024)
    refs=arr(ref);verdict=dict(enum=['PASS','FAIL','REVIEW_REQUIRED'])
    target=dict(oneOf=[obj(dict(kind=dict(const='attribution'),recordRef=ref,issueId=ident)),obj(dict(kind=dict(const='finding'),recordRef=ref,findingId=ident)),
        obj(dict(kind=dict(const='verdict'),recordRef=ref,field=dict(enum=['technical','fidelity','operator-check','overall']+['rule:'+r for r in RULES]))),
        obj(dict(kind=dict(const='feedback'),recordRef=ref)),
        obj(dict(kind=dict(enum=['verification','operator-result']),recordRef=ref,testId=ident)),
        obj(dict(kind=dict(const='legacy-entry'),recordRef=ref,pointer=ident))])
    disposition=obj(dict(target=target,status=dict(enum=['RESOLVED','JUSTIFIED_HOLD','UNRESOLVED']),reason=s,
        evidenceRefs=refs,authorityRef=ref,operatorRetryReady=dict(const=True)),['target','status','reason'])
    fields=dict(verificationVersion=dict(const=2),requestDigest=dict(type='string',pattern='^[0-9a-f]{64}$'),
        ruleResults=arr(obj(dict(ruleId=dict(enum=list(RULES)),verdict=verdict,reason=s))),
        review=obj(dict(report=s,observations=arr(obj(dict(claim=s,refs=refs),['claim'])),
            fidelity=dict(enum=['sufficient','insufficient','unknown'])),['report','fidelity']),
        nonContribution=s,lineageAssessment=dict(LINEAGE,properties=dict(LINEAGE['properties'],reason=s)),verificationResults=arr(result_schema(ref)),
        evidenceChecks=arr(evidence_schema(ref)),findings=arr(obj(dict(id=ident,
            severity=dict(enum=['blocker','material','minor','nit']),target=s,reason=s,refs=refs),['id','severity','target','reason'])),
        priorDispositions=arr(disposition),reuse=arr(obj(dict(target=target,reason=s,evidenceRefs=refs),['target','reason'])))
    required=['verificationVersion','requestDigest','ruleResults','review','nonContribution','lineageAssessment']
    if stage in ('design-review','implementation'):
        fields['technical']=obj(dict(verdict=verdict,reason=s));required.append('technical')
    return obj(fields,required)


def collect_refs(payload, stage, *, review=False):
    """Only documented use-sites. Preserve paths and reject conflicting identities."""
    pairs=[]
    def add(values,path):
        array(values,path)
        for i,ref in enumerate(values):pairs.append((ref,f'{path}/{i}'))
    def decision(row,path):
        if 'applicabilityDecision' in row:add(row['applicabilityDecision'].get('evidenceRefs',[]),path+'/applicabilityDecision/evidenceRefs')
    if review:
        for i,o in enumerate(payload.get('review',{}).get('observations',[])):add(o.get('refs',[]),f'/payload/review/observations/{i}/refs')
        for key in ('verificationResults','evidenceChecks','findings','priorDispositions','reuse'):
            for i,row in enumerate(payload.get(key,[])):
                path=f'/payload/{key}/{i}'
                for field in ('evidenceRefs','sourceRefs','refs'):
                    if field in row:add(row[field],path+'/'+field)
                for field in ('targetRef','authorityRef'):
                    if field in row:pairs.append((row[field],path+'/'+field))
                if key in ('priorDispositions','reuse') and 'target' in row:pairs.append((row['target']['recordRef'],path+'/target/recordRef'))
                decision(row,path)
    elif stage=='plan-review':
        add(payload.get('sourceRefs',[]),'/payload/sourceRefs')
        if 'legacyAttribution' in payload:add(payload['legacyAttribution'].get('evidenceRefs',[]),'/payload/legacyAttribution/evidenceRefs')
    elif stage=='design-review':
        e=payload['effective']
        for i,row in enumerate(e['actions']):add(row.get('sourceRefs',[]),f'/payload/effective/actions/{i}/sourceRefs')
        for i,row in enumerate(e['verificationDetails']):decision(row,f'/payload/effective/verificationDetails/{i}')
    elif stage=='implementation':
        add(payload['implementation']['sourceRefs'],'/payload/implementation/sourceRefs')
        for i,row in enumerate(payload['executedTests']):
            add(row.get('evidenceRefs',[]),f'/payload/executedTests/{i}/evidenceRefs');decision(row,f'/payload/executedTests/{i}')
        for i,row in enumerate(payload['coverage']):add(row['implementationRefs'],f'/payload/coverage/{i}/implementationRefs')
    elif stage=='completion':
        for key in ('acChecks','verificationResults','findings','priorDispositions'):
            for i,row in enumerate(payload.get(key,[])):
                path=f'/payload/{key}/{i}'
                for field in ('evidenceRefs','refs'):
                    if field in row:add(row[field],path+'/'+field)
                if key in ('priorDispositions','reuse') and 'target' in row:pairs.append((row['target']['recordRef'],path+'/target/recordRef'))
                if 'authorityRef' in row:pairs.append((row['authorityRef'],path+'/authorityRef'))
                decision(row,path)
    result={};identities={}
    for ref,path in pairs:
        require(type(ref) is dict and set(ref)=={'kind','id','revision','digest'},path,'referenceShape','standard RecordRef')
        key=(ref['kind'],ref['id'],ref['revision'])
        require(key not in identities or identities[key]==ref['digest'],path,'referenceIdentity','one digest for same identity','REFERENCE_CONFLICT')
        identities[key]=ref['digest'];result.setdefault(digest(ref),dict(ref=ref,paths=[]))['paths'].append(path)
    return [result[k] for k in sorted(result)]


def validate_review(response,stage,validate_ref):
    from .project_plan_structure import RULES
    required=('verificationVersion','requestDigest','ruleResults','review','nonContribution','lineageAssessment')
    exact(response,required+(('technical',) if stage in ('design-review','implementation') else ()),
        '/payload',('verificationResults','evidenceChecks','findings','priorDispositions','reuse'))
    require(type(response['verificationVersion']) is int and response['verificationVersion']==2,'/payload/verificationVersion','version','2')
    text(response['nonContribution'],'/payload/nonContribution')
    exact(response['review'],('report','fidelity'),'/payload/review',('observations',))
    text(response['review']['report'],'/payload/review/report')
    require(response['review']['fidelity'] in ('sufficient','insufficient','unknown'),'/payload/review/fidelity','enum','fidelity')
    array(response['review'].get('observations',[]),'/payload/review/observations')
    for i,o in enumerate(response['review'].get('observations',[])):
        exact(o,('claim',),f'/payload/review/observations/{i}',('refs',));text(o['claim'],f'/payload/review/observations/{i}/claim')
    array(response['ruleResults'],'/payload/ruleResults');seen=set()
    for i,row in enumerate(response['ruleResults']):
        p=f'/payload/ruleResults/{i}';exact(row,('ruleId','verdict','reason'),p)
        require(row['ruleId'] in RULES and row['ruleId'] not in seen,p+'/ruleId','membership','distinct known Rule');seen.add(row['ruleId'])
        require(row['verdict'] in ('PASS','FAIL','REVIEW_REQUIRED'),p+'/verdict','enum','verdict');text(row['reason'],p+'/reason')
    if 'technical' in response:
        exact(response['technical'],('verdict','reason'),'/payload/technical')
        require(response['technical']['verdict'] in ('PASS','FAIL','REVIEW_REQUIRED'),'/payload/technical/verdict','enum','verdict')
        text(response['technical']['reason'],'/payload/technical/reason')
    array(response.get('findings',[]),'/payload/findings');seen=set()
    for i,f in enumerate(response.get('findings',[])):
        p=f'/payload/findings/{i}';exact(f,('id','severity','target','reason'),p,('refs',));identifier(f['id'],p+'/id')
        require(f['id'] not in seen,p+'/id','unique','unique finding');seen.add(f['id'])
        require(f['severity'] in ('blocker','material','minor','nit'),p+'/severity','enum','severity')
        for k in ('target','reason'):text(f[k],p+'/'+k)
    for use in collect_refs(response,stage,review=True):reference(use['ref'],use['paths'][0],validate_ref)


def review_issues(response,stage,*,facts=(),writer=None):
    from .project_plan_structure import RULES
    issues=[];rules={r['ruleId']:r for r in response['ruleResults']}
    for r in RULES:
        if r not in rules or rules[r]['verdict']!='PASS' or not rules[r]['reason'].strip():issues.append(dict(path='/ruleResults',reason='Rule-unassessed-or-nonpass',ruleId=r))
    if stage in ('design-review','implementation') and (response['technical']['verdict']!='PASS' or not response['technical']['reason'].strip()):issues.append(dict(path='/technical',reason='technical-nonpass'))
    if response['review']['fidelity']!='sufficient' or not response['review']['report'].strip():issues.append(dict(path='/review',reason='review-insufficient'))
    if not response['nonContribution'].strip():issues.append(dict(path='/nonContribution',reason='independence-unexplained'))
    if any(f['severity'] in ('material','blocker') for f in response.get('findings',[])):issues.append(dict(path='/findings',reason='major-unresolved'))
    if stage in ('implementation','completion'):
        refs={digest(r) for o in response['review'].get('observations',[]) for r in o.get('refs',[])}
        if not any(digest(f['ref']) in refs and f.get('writer')==writer and f.get('available') and not f.get('canonical') for f in facts):
            issues.append(dict(path='/review/observations',reason='INDEPENDENT_OBSERVATION_REQUIRED'))
    return issues



def prior_targets(ref,content,stage,*,conditions=(),superseded=False):
    """Enumerate actual source results, not copies of upstream result lists."""
    rows=[];seen=set();byid={r['testId']:r for r in conditions}
    def add(kind,selector,**facts):
        target=dict(kind=kind,recordRef=ref,**selector);key=digest(target)
        if key not in seen:rows.append(dict(target=target,**facts));seen.add(key)
    findings=content.get('findings',content.get('technical',{}).get('findings',[]))
    for i,r in enumerate(findings):
        if type(r) is not dict:continue
        selector={'findingId':r['id']} if r.get('id') else {'pointer':f'/technical/findings/{i}'}
        add('finding' if r.get('id') else 'legacy-entry',selector,blocking=r.get('severity') in ('material','blocker'),reason=r.get('reason',r.get('description','')))
    for field,value in [('overall',content.get('verdict')),('technical',content.get('technical',{}).get('verdict')),
                        ('fidelity',content.get('review',content.get('mappingAssessment',content.get('coverageAssessment',{}))).get('fidelity'))]:
        if value and value not in ('PASS','sufficient'):add('verdict',{'field':field},blocking=True,result=value)
    for r in content.get('ruleResults',[]):
        if r.get('verdict')!='PASS':add('verdict',{'field':'rule:'+r['ruleId']},blocking=True,result=r.get('verdict'))
    verification_rows=content.get('verificationBinding',{}).get('results',content.get('verificationResults',content.get('executedTests',[])))
    for r in verification_rows:
        k=r.get('testId',r.get('id'));result=r.get('result',{'passed':'PASS','failed':'FAIL','not-run':'NOT_RUN','unknown':'UNKNOWN'}.get(r.get('outcome')))
        if result not in ('FAIL','UNKNOWN','NOT_RUN'):continue
        c=byid.get(k);before=bool(c and c.get('due') in STAGES and stage in STAGES and STAGES.index(stage)<STAGES.index(c['due']))
        add('verification',{'testId':k},blocking=True,result=result,conditionDigest=r.get('conditionDigest',c.get('conditionDigest') if c else None),
            performer=c.get('performer') if c else None,beforeDue=before,sourceStage=stage,
            autoClosed='superseded-before-due' if superseded and before and result=='NOT_RUN' else None)
    return rows


def validate_prior_response(response,targets,validate_ref):
    known={digest(r['target']):r for r in targets};seen=set()
    for key in ('priorDispositions','reuse'):
        array(response.get(key,[]),'/payload/'+key)
        for i,row in enumerate(response.get(key,[])):
            p=f'/payload/{key}/{i}'
            exact(row,('target','reason')+(('status',) if key=='priorDispositions' else ()),p,
                  ('evidenceRefs','authorityRef','operatorRetryReady') if key=='priorDispositions' else ('evidenceRefs',))
            target=row['target'];require(type(target) is dict,p+'/target','shape','typed target')
            token=digest(target);require(token in known and token not in seen,p+'/target','membership','distinct target from current request','PRIOR_TARGET_INVALID');seen.add(token)
            text(row['reason'],p+'/reason')
            if key=='priorDispositions':
                require(row['status'] in ('RESOLVED','JUSTIFIED_HOLD','UNRESOLVED'),p+'/status','enum','disposition')
                if 'operatorRetryReady' in row:
                    require(row['operatorRetryReady'] is True and row['status']=='UNRESOLVED' and target['kind']=='verification' and known[token].get('performer')=='operator',p+'/operatorRetryReady','operator-retry','unresolved operator verification only')
            for j,r in enumerate(row.get('evidenceRefs',[])):reference(r,f'{p}/evidenceRefs/{j}',validate_ref)
            if 'authorityRef' in row:reference(row['authorityRef'],p+'/authorityRef',validate_ref)


def prior_issues(targets,response,conditions,binding,*,operator_confirmation=None,evidence_facts=()):
    current={c['testId']:c for c in conditions};results={r['testId']:r for r in binding['results']}
    available={digest(f['ref']) for f in evidence_facts if f.get('available')}
    dispositions={digest(r['target']):r for r in response.get('priorDispositions',[])}
    reuse={digest(r['target']):r for r in response.get('reuse',[])}
    confirmed=set((operator_confirmation or {}).get('testIds',[]));issues=[];pending=[];closed=[]
    for old in targets:
        t=old['target'];token=digest(t);row=dispositions.get(token);k=t.get('testId');c=current.get(k);r=results.get(k,{})
        if not old.get('blocking') or old.get('autoClosed'):
            closed.append(dict(target=t,reason=old.get('autoClosed','not-major')));continue
        # A future result is not a current-stage failure. Formal replacement
        # closes it later; this branch neither claims PASS nor records closure.
        if t['kind']=='verification' and old.get('beforeDue') and old.get('result')=='NOT_RUN' and STAGES.index(binding.get('stage','completion'))<=STAGES.index(old.get('sourceStage','plan-review')):
            continue
        same=bool(c and old.get('conditionDigest')==c['conditionDigest'])
        if t['kind']=='verification' and same and old.get('result')=='NOT_RUN' and not required_for_stage(c,binding.get('stage','completion')):
            continue
        if t['kind']=='verification' and old.get('beforeDue') and old.get('result') in ('NOT_RUN','UNKNOWN') and same and r.get('result')=='PASS' and not any(x.get('testId')==k for x in binding['issues']):
            closed.append(dict(target=t,reason='later-verified-pass'));continue
        if old.get('operatorSameClaim') and old.get('result')=='NOT_RUN' and same and k in confirmed:
            closed.append(dict(target=t,reason='native-PASS'));continue
        if token in reuse and old.get('resolvedBy') and old.get('reuseCurrent') and reuse[token]['reason'].strip():continue
        repaired=bool(row and row.get('operatorRetryReady') and row['reason'].strip() and row.get('evidenceRefs') and all(digest(r) in available for r in row['evidenceRefs']))
        if t['kind']=='verification' and same and c['performer']=='operator' and (repaired or old.get('operatorSameClaim') and old.get('result')=='NOT_RUN'):
            if k in confirmed:closed.append(dict(target=t,reason='native-PASS'));continue
            if not required_for_stage(c,binding.get('stage','completion')):continue
            if r.get('result')=='NOT_RUN':pending.append(t);continue
        if row and row['status']=='RESOLVED' and row['reason'].strip() and row.get('evidenceRefs') and all(digest(r) in available for r in row['evidenceRefs']):
            if t['kind']!='verification':continue
            if not same:continue  # R explains impact; current conditions remain independently mandatory.
            if r.get('result')=='PASS' and not any(x.get('testId')==k for x in binding['issues']):continue
            if r.get('result')=='NOT_APPLICABLE' and not any(x.get('testId')==k for x in binding['issues']):
                # check_results already requires the author's current proposal,
                # permitted applicability and available evidence, plus R agreement.
                closed.append(dict(target=t,reason='reviewed-current-non-applicability'));continue
        issues.append(dict(target=t,path='/priorDispositions',reason='prior-unresolved'))
    return dict(issues=issues,pendingOperatorTargets=pending,closed=closed,reviewReady=not issues,
                ready=not issues and not pending)


def validate_record_ref(ref):
    from . import draft_store as ds, project_revision as rev
    ds.exact(ref,('kind','id','revision','digest'))
    ds.need(ref['kind'] in ('proposal','observation','feedback','feedback-response','a-check','evaluation','fix','withdrawal','approval','binding','claim','admission','bcheck','decision'))
    ds.uid(ref['id']);ds.integer(ref['revision'],1);rev.hexhash(ref['digest'])
