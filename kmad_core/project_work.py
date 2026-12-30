"""Project-local work owner. All current stages share the same publication path.

Semantic judgments belong to participants. This owner checks registered facts,
references, authenticated provenance and the prerequisites of native decisions.
"""
import copy
import difflib
import uuid
import contextvars
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from . import draft_store as ds
from . import project_work_schema as schema
from . import project_plan_agreement as agreement
from . import project_change_impact as change_impact
from .project_work_store import RecordUnavailable, Store
from .project_lineage import key as actor_key
from .project_plan_validation import require, diagnostic_field

GATES = ('plan','design','implementation','completion')
DUE_RESULT_MISSING = 'Due condition lacks the required result'
REVIEW_CONTRACT_VERSION = 3
READ_CONTRACT = 2
PREVIOUS = dict(plan='outcome',design='plan',implementation='design',completion='implementation',feedback='completion')
AUTHOR = {stage:('author' if stage in GATES else 'strategy') for stage in schema.STAGES}
RULE_PATH = Path(__file__).resolve().parent.parent/'governor-kmad/definition/standing-core-rule-set.json'


class _ReferenceError(ds.DraftError):
    """Public reference details inside the existing open common-work envelope."""
    def __init__(self,issues):
        super().__init__(issues[0]['code'])
        self.reference_issues=issues

    def payload(self):
        value=super().payload()
        value['workData']=dict(readContract=READ_CONTRACT,referenceDiagnostics=dict(
            readContract=READ_CONTRACT,clearance=False,issues=self.reference_issues))
        return value


_transaction=contextvars.ContextVar('common_transaction',default=None)
def now():return _transaction.get()['time'] if _transaction.get() else datetime.now(timezone.utc).isoformat()
def uid():
    tx=_transaction.get()
    if tx is None:return str(uuid.uuid4())
    tx['counter']+=1
    return str(uuid.uuid5(uuid.UUID(tx['id']),str(tx['counter'])))

@contextmanager
def transaction(owner,operation_id,receipt=None):
    at=receipt.get('createdAt') if receipt else None
    at=at or now();token=_transaction.set(dict(id=operation_id,time=at,counter=0))
    owner.store.transaction_time=at
    try:yield
    finally:_transaction.reset(token)
def identity(context):return actor_key(context.provenance())
def check(ok,path,expected,code='INVALID_INPUT'):
    require(ok,path,'common-contract',expected,code)


def rule_set():return ds.decode(RULE_PATH.read_bytes(),1024*1024)


def validate_document(value):
    from .project_document import validate_origin, DOCUMENT_LIMIT
    ds.exact(value, ('kind','schemaVersion','documentId','documentRevision','workspace','origin','adoptionRef','commonStateRef')+
        tuple(k for k in ('participantHistory','targetCodeBinding') if k in value))
    ds.need(value['kind']=='kmad-project' and value['schemaVersion']==4,'UNKNOWN_SCHEMA_VERSION')
    ds.uid(value['documentId']);ds.integer(value['documentRevision']);ds.workspace(value['workspace'])
    ds.need(len(value['workspace']['projects'])==1 and value['workspace']['selectedProjectId']==value['workspace']['projects'][0]['id'])
    validate_origin(value['origin'])
    from .project_protocol import validate_shape
    validate_shape(value['commonStateRef'],dict(oneOf=[dict(type='null'),
        dict(type='object',properties=dict(format=dict(enum=[1,2,3]),digest=schema.HASH),required=['format','digest'],additionalProperties=False)]))
    if 'targetCodeBinding' in value:
        from .project_target_binding import validate
        validate(value['targetCodeBinding'])
    if 'participantHistory' in value:
        from .project_lineage import validate
        validate(value['participantHistory'])
    ref=value['adoptionRef']
    if ref is not None:
        ds.exact(ref,('definitionDigest','instanceId','documentPath'))
        ds.need(ref['instanceId']=='project-'+value['documentId'],'IDENTITY_MISMATCH')
        ds.text(ref['documentPath']);validate_shape(ref['definitionDigest'],schema.HASH)
    ds.need(len(ds.encode(value))<=DOCUMENT_LIMIT,'SIZE_LIMIT')


class Owner:
    def __init__(self, document, context=None, registry=None, session=None, *, cache_resolved=False):
        self.d=document;self.context=context;self.registry=registry;self.session=session
        self.store=Store(document, cache_resolved=cache_resolved);self.m=self.store.manifest
        self.writer=context.provenance() if context else dict(role='operator')
        self.actor=identity(context) if context else 'operator'
        self.operator_results=[]

    def expected(self, session):
        return dict(session=session,manifestRef=self.d.document.get('commonStateRef'))

    def content(self, c, *, resolver=None):
        from .project_protocol import validate_shape
        validate_shape(c,schema.CONTENT)
        if 'text' in c:
            check(bool(c['text'].strip()),'/content/text','nonempty content')
            check(len(c['text'].encode('utf-8'))<=1024*1024,'/content/text','at most 1 MiB inline UTF-8','SIZE_LIMIT')
            return c['text']
        try:value=(resolver or self.store.resolve)(c['ref'])
        except ds.DraftError as exc:
            # Only a nonexistent input Ref is correctable here. Stored-data
            # corruption keeps its original diagnostics and report-limit route.
            if exc.code!='REFERENCE_NOT_FOUND':raise
            with diagnostic_field('/content/ref','content-reference','available exact content reference',
                                  self.context.role if self.context else 'operator'):
                raise
        selector=c.get('selector')
        if selector:
            check(selector.startswith('/') and '..' not in selector,'/selector','JSON Pointer')
            for part in selector[1:].split('/'):
                part=part.replace('~1','/').replace('~0','~')
                if isinstance(value,list):
                    check(part.isdecimal() and int(part)<len(value),'/selector','existing array item');value=value[int(part)]
                else:
                    check(isinstance(value,dict) and part in value,'/selector','existing member');value=value[part]
        return value

    def document_content(self, c, *, resolver=None):
        value=self.content(c,resolver=resolver)
        depth=0
        while isinstance(value,dict) and ('content' in value or 'capturedText' in value):
            depth+=1;check(depth<=64,'/content','acyclic content reference')
            if 'capturedText' in value:return value['capturedText']
            value=value['content']
            if isinstance(value,dict) and ('text' in value or 'ref' in value):value=self.content(value,resolver=resolver)
        return value

    def observe(self, ref):
        """A host read, not a claim of execution or semantic sufficiency."""
        before=self.store.records_written;result=self.material(dict(content=dict(ref=ref)))
        if self.store.records_written==before:return result
        oid=str(uuid.uuid5(uuid.NAMESPACE_URL,self.store.project+ds.digest(result)))
        self.store.commit(oid,self.writer,ds.digest(dict(observe=ref,writer=self.writer)),dict(observationRef=result))
        return result

    def material(self, p, *, observation=False):
        if 'content' in p and 'ref' in p['content'] and not observation:
            self.content(p['content'])
            ref=p['content']['ref']
            lookup=dict(method='common-record-read',content=p['content'],actor=self.actor)
            prior=self.store.lookup('material',lookup)
            if prior:return prior
            body=dict(id=uid(),revision=1,createdAt=now(),
                content=dict(p['content']),observedRefs=[ref],provenance=self.writer,
                sourceClass='host-observation',method='common-record-read',
                limitations='Content read only; no execution asserted.')
            result=self.store.record('material',body);self.store.remember('material',lookup,result);return result
        body=dict(id=uid(),revision=1,createdAt=now(),provenance=self.writer,
                  sourceClass='host-observation' if observation else 'agent-material')
        semantic=None
        if 'target' in p:
            from .project_target_files import Files
            ds.need(self.session is not None,'TARGET_UNAVAILABLE')
            files=Files(self.d,self.session,self.context)
            path=files.path('target',p['target']);raw=files.read(path)
            from .project_work_store import sha
            check(sha(raw)==p['contentSha256'],'/payload/contentSha256','current bytes','FILE_STALE')
            semantic=dict(scope=dict(projectId=self.store.project,kind='project-target'),
                          locator=path.relative_to(files.root).as_posix(),contentSha256=sha(raw))
            import base64
            body.update(content=semantic,sourceClass='host-observation')
            try:body['capturedText']=raw.decode('utf-8')
            except UnicodeDecodeError:body['capturedBytesBase64']=base64.b64encode(raw).decode()
        else:body['content']=copy.deepcopy(p['content']);self.content(p['content'])
        lookup=dict(content=body['content'],actor=self.actor,sourceClass=body['sourceClass'])
        prior=self.store.lookup('material',lookup)
        if prior and not observation:return prior
        result=self.store.record('material',body,semantic=semantic)
        self.store.remember('material',lookup,result);return result

    def dependency(self, ref, seen=None, *, purpose='evidence'):
        """Check saved records, or explicit Target leaves; containers never imply live traversal."""
        body={};check_purpose='record';relative=None
        try:
            seen=set() if seen is None else set(seen)
            ds.need(ds.digest(ref) not in seen and len(seen)<64,'REFERENCE_CYCLE')
            seen.add(ds.digest(ref))
            saved=self._record_evidence(ref)
            body=saved['body']
            c=body.get('content',{})
            kind=self._observation_kind(body,ref['kind'])
            result=dict(ref=ref,readContract=READ_CONTRACT,checkPurpose='record',dependencyState='same',available=True,
                provenance=body.get('provenance'),sourceClass=body.get('sourceClass','historical'),
                observationKind=kind,liveChecked=False,resolvedChecks=[],issues=[])
            if isinstance(c,dict) and 'availability' in c:result['sourceAvailability']=c['availability']
            if kind=='target-scan':result['complete']=c['scan']['result'].get('complete')
            if purpose=='record' or (purpose=='observation' and body.get('method')=='common-record-read'):
                return result
            if kind=='target-file':
                check_purpose='live';relative=c['locator']
                from .project_target_files import Files
                from .project_work_store import sha
                if self.context is not None and self.session is not None:
                    f=Files(self.d,self.session,self.context);raw=f.read(f.path('target',c['locator']))
                else:
                    from .project_target_binding import resolve
                    from .project_target_files import file_relative, ancestors, read_handle, MAX_FILE
                    root,token,_=resolve(self.d);path=root/file_relative(c['locator'])
                    with ancestors(path.parent),read_handle(path,root) as stream:raw=stream.read(MAX_FILE+1)
                    ds.need(len(raw)<=MAX_FILE,'SIZE_LIMIT')
                ds.need(sha(raw)==c['contentSha256'],'EVIDENCE_CONTENT_CHANGED')
            elif kind=='target-scan':
                check_purpose='live'
                ds.need(c.get('availability')=='available' and c['scan']['result'].get('complete') is True,'EVIDENCE_UNAVAILABLE')
                from .project_source_scan import refresh
                refresh(c,document=self.d)
            if check_purpose=='live':
                result.update(checkPurpose='live',liveChecked=True)
                leaf={k:v for k,v in result.items() if k not in ('issues','resolvedChecks','readContract')}
                if kind=='target-file':leaf['targetRelativePath']=relative
                else:leaf['scanRequest']=copy.deepcopy(c['scan']['request'])
                result['resolvedChecks']=[leaf]
                return result
            # All public KINDS (including matrix/assessment/outcome/message/history)
            # are readable containers. Only host-captured material wrappers are transparent.
            if ref['kind']=='material' and body.get('sourceClass')=='host-observation':
                edges=[('/observedRefs/'+str(i),r) for i,r in enumerate(body.get('observedRefs',[]))]
                if isinstance(c,dict) and 'ref' in c:edges.append(('/content/ref',c['ref']))
                children={}
                for path,child in edges:
                    key=ds.digest(child)
                    if key not in children:children[key]=self.dependency(child,seen,purpose=purpose)
                    dep=children[key]
                    result['issues'].extend(dict(i,path=path+i['path']) for i in dep['issues'])
                for dep in children.values():result['resolvedChecks'].extend(dep['resolvedChecks'])
                result['available']=all(d['available'] for d in children.values())
                if any(d['checkPurpose']=='live' for d in children.values()):result['checkPurpose']='live'
                result['liveChecked']=bool(result['resolvedChecks']) and all(d['liveChecked'] for d in result['resolvedChecks'])
                if not result['available']:
                    result['dependencyState']='changed' if any(d['dependencyState']=='changed' for d in children.values()) else 'unavailable'
            return result
        except (ds.DraftError,OSError) as exc:
            from .project_work_store import IntegrityError, RecordUnavailable
            if isinstance(exc,(IntegrityError,RecordUnavailable)):raise
            code=getattr(exc,'code','IO_UNAVAILABLE')
            issue=self.reference_issue(getattr(exc,'reference_ref',ref),'',code,check_purpose,
                target_relative_path=getattr(exc,'target_relative_path',relative))
            result=dict(ref=ref,readContract=READ_CONTRACT,checkPurpose=check_purpose,
                dependencyState='changed' if code in ('EVIDENCE_CONTENT_CHANGED','FILE_STALE') else 'unavailable',
                available=False,liveChecked=False,resolvedChecks=[],issues=[issue],
                sourceClass=body.get('sourceClass','historical'),provenance=body.get('provenance'),
                observationKind=self._observation_kind(body,ref['kind']))
            c=body.get('content',{})
            if isinstance(c,dict) and 'availability' in c:result['sourceAvailability']=c['availability']
            if result['observationKind']=='target-scan':result['complete']=c['scan']['result'].get('complete')
            return result

    @staticmethod
    def _observation_kind(body,record_kind='material'):
        if record_kind!='material':return 'record-only'
        c=body.get('content',{})
        if isinstance(c,dict) and isinstance(c.get('scope'),dict) and c['scope'].get('kind')=='project-target':return 'target-file'
        if isinstance(c,dict) and c.get('method')=='bounded-source-scan/v2':return 'target-scan'
        if body.get('method')=='common-record-read':return 'record-read'
        return {'agent-material':'agent-statement','operator-result':'operator-result'}.get(body.get('sourceClass'),'record-only')

    @staticmethod
    def reference_issue(ref,path,code,purpose,*,target_relative_path=None):
        from .project_plan_validation import safe_target_relative_path
        recovery=dict(operation='history_read',nextActor='reviewer',guide='reference/selected-read')
        if purpose=='live':recovery=dict(operation='material_save',nextActor='reviewer',guide='recovery/stale')
        messages={
            'EVIDENCE_CONTENT_CHANGED':'Target content differs from this evidence; obtain the needed current evidence.',
            'EVIDENCE_UNAVAILABLE':'The saved observation is incomplete or unavailable; inspect its coverage.',
            'SCAN_SCOPE_DENIED':'Target safety checks denied this scan location.',
            'OBSERVATION_REQUIRED':'A current host-observed Target file or scan is required for this result.',
            'LEGACY_REVIEW_REASSESSMENT_REQUIRED':'Legacy dependency failure has no exact cause. Resolve any non-PASS verdict and current basis findings first; a new evaluation is required before reusing this result.'}
        if code=='LEGACY_REVIEW_REASSESSMENT_REQUIRED':recovery=dict(operation='evaluation_save',nextActor='reviewer',guide='recovery/findings')
        issue=dict(code=code,path=path,ref=copy.deepcopy(ref),checkPurpose=purpose,
            message=messages.get(code,'Reference check failed ('+code+'); inspect this exact reference and use the normal recovery flow.'),recovery=recovery)
        relative=safe_target_relative_path(target_relative_path)
        if relative is not None:issue['targetRelativePath']=relative
        return issue

    def reference_issues(self,ref,path,*,purpose='record',binding=False):
        dep=self.dependency(ref,purpose=purpose)
        issues=[dict(i,path=path+i['path']) for i in dep['issues']]
        if binding and dep['available'] and self._record_evidence(ref)['target']:
            from .project_target_binding import resolve
            try:resolve(self.d)
            except ds.DraftError as exc:issues.append(self.reference_issue(ref,path,exc.code,'record'))
        return issues

    def require_record(self,ref,path,*,binding=False):
        issues=self.reference_issues(ref,path,binding=binding)
        if issues:raise _ReferenceError(issues)

    def _evidence_original(self,ref,body,*,require_complete):
        """Shared captured-byte/scan identity validation; completeness is a separate caller contract."""
        c=body.get('content',{});target=False
        if isinstance(c,dict) and isinstance(c.get('scope'),dict) and c['scope'].get('kind')=='project-target':
            import base64
            from .project_work_store import sha
            ds.need(c['scope'].get('projectId')==self.store.project,'IDENTITY_MISMATCH')
            ds.need(('capturedText' in body)!=('capturedBytesBase64' in body),'EVIDENCE_CONTENT_UNVERIFIED')
            try:raw=body['capturedText'].encode('utf-8') if 'capturedText' in body else base64.b64decode(body['capturedBytesBase64'],validate=True)
            except (ValueError,TypeError):raise ds.DraftError('EVIDENCE_CONTENT_UNVERIFIED') from None
            ds.need(sha(raw)==c['contentSha256'],'EVIDENCE_CONTENT_UNVERIFIED');target=True
        if isinstance(c,dict) and c.get('method')=='bounded-source-scan/v2':
            from .project_content_identity import scan_identity
            from .plan_governance import digest
            scan=c['scan'];logical=scan_identity(scan)
            if require_complete:ds.need(c.get('availability')=='available' and scan['result'].get('complete') is True,'EVIDENCE_UNAVAILABLE')
            if scan['version']==3:
                ds.need(logical==scan['contentIdentity'] and digest(logical)==scan['contentDigest'],'EVIDENCE_CONTENT_UNVERIFIED')
                ds.need(ref['digest']==ds.digest(dict(projectId=self.store.project,scope='project-target',scan=logical)),
                        'EVIDENCE_CONTENT_UNVERIFIED')
            target=True
        return target

    def _record_evidence(self, ref, seen=None):
        """Read immutable evidence, without asserting that today's Target matches it."""
        seen=set() if seen is None else set(seen);key=ds.digest(ref)
        ds.need(key not in seen and len(seen)<64,'REFERENCE_CYCLE');seen.add(key)
        cache=getattr(self,'_record_evidence_cache',{})
        if key in cache:
            ds.need(len(seen)+cache[key]['depth']<=64,'REFERENCE_CYCLE')
            return cache[key]
        body=self.store.resolve(ref);c=body.get('content',{});depth=0
        target=self._evidence_original(ref,body,require_complete=False)
        refs=list(body.get('observedRefs',[]))
        if isinstance(c,dict) and 'ref' in c:refs.append(c['ref'])
        if ref['kind']=='subject':
            refs.extend(body.get('adoptedMaterials',[]));refs.extend(v['ref'] for v in body.get('documents',{}).values() if 'ref' in v)
        if ref['kind'] in ('evaluation','decision'):
            if body.get('subjectRef'):refs.append(body['subjectRef'])
            for field in ('evidenceRefs','observationRefs','evaluationRefs','operatorResultRefs'):refs.extend(body.get(field,[]))
            for field in ('judgment','nonContribution','reviewScope','limits'):
                value=body.get(field,{})
                if isinstance(value,dict) and 'ref' in value:refs.append(value['ref'])
            for row in body.get('ruleResults',[]):
                refs.extend(row.get('observationRefs',[]))
                if 'ref' in row.get('reason',{}):refs.append(row['reason']['ref'])
            for value in (body.get('conditionDefinitionReview',{}).get('reason',{}),body.get('priorDisposition',{}).get('explanation',{})):
                if 'ref' in value:refs.append(value['ref'])
        if ref['kind'] in ('evaluation','decision','work'):
            for field in ('conditionResults','reportedResults','confirmedResults'):
                for row in body.get(field,[]):
                    result=row['result'] if isinstance(row.get('result'),dict) else row
                    refs.extend(result.get('evidenceRefs',[]))
                    if 'ref' in result.get('reason',{}):refs.append(result['reason']['ref'])
        # basis, previous*, parentRef and relatedRefs are not recursive evidence edges.
        for child in refs:
            try:saved=self._record_evidence(child,seen)
            except ds.DraftError as exc:
                if not hasattr(exc,'reference_ref'):exc.reference_ref=child
                raise
            target=saved['target'] or target;depth=max(depth,1+saved['depth'])
        result=dict(body=body,sourceClass=body.get('sourceClass'),target=target,depth=depth)
        cache[key]=result;self._record_evidence_cache=cache
        return result

    def _saved_evidence(self, ref, seen=None):
        """Read immutable evidence, without asserting that today's Target matches it."""
        seen=set() if seen is None else set(seen);key=ds.digest(ref)
        ds.need(key not in seen and len(seen)<64,'REFERENCE_CYCLE');seen.add(key)
        cache=getattr(self,'_saved_evidence_cache',{})
        if key in cache:
            ds.need(len(seen)+cache[key]['depth']<=64,'REFERENCE_CYCLE')
            return cache[key]
        body=self.store.resolve(ref);c=body.get('content',{});depth=0
        target=self._evidence_original(ref,body,require_complete=True)
        refs=list(body.get('observedRefs',[]))
        if isinstance(c,dict) and 'ref' in c:refs.append(c['ref'])
        if ref['kind']=='subject':
            refs.extend(body.get('adoptedMaterials',[]));refs.extend(v['ref'] for v in body.get('documents',{}).values() if 'ref' in v)
        for child in refs:
            saved=self._saved_evidence(child,seen);target=saved['target'] or target;depth=max(depth,1+saved['depth'])
        result=dict(body=body,sourceClass=body.get('sourceClass'),target=target,depth=depth)
        cache[key]=result;self._saved_evidence_cache=cache
        return result

    def _saved_decision(self, ref):
        """Resolve the original approval binding, not a new evaluator admission."""
        cache=getattr(self,'_saved_decision_cache',{});key=ds.digest(ref)
        if key in cache:return cache[key]
        d=self.store.resolve(ref);s=self.store.resolve(d['subjectRef'])
        check(ref['kind']=='decision' and d.get('operatorConfirmed') is True and
              d['stage']==s['stage'] and d['conditions']==s['conditions'] and d['basis']==s['basis'],
              '/decisionRef','intact saved approval binding')
        for e_ref in d['evaluationRefs']:
            e=self.store.resolve(e_ref)
            check(e_ref['kind']=='evaluation' and e['subjectRef']==d['subjectRef'] and e['ruleSetRef']==s['ruleSetRef'],
                  '/evaluationRefs','original evaluation of the approved subject')
            review=e.get('conditionDefinitionReview')
            if review:check(review['conditionsDigest']==ds.digest(d['conditions']),'/evaluationRefs','original condition definitions')
        cache[key]=d;self._saved_decision_cache=cache
        return d

    def _saved_condition(self, subject, condition, selected):
        """Only a matching, due, applicable result actually covered by an earlier approval."""
        if subject['stage'] not in GATES or condition['due'] not in GATES:return False
        cache=getattr(self,'_saved_condition_bases',{});basis_key=ds.digest(subject['basis'])
        if basis_key not in cache:
            pending=list(subject['basis'].values());seen=set();decisions=[]
            while pending:
                ref=pending.pop()
                if ref is None:continue
                key=ds.digest(ref)
                if key in seen:continue
                ds.need(len(seen)<64,'REFERENCE_CYCLE');seen.add(key)
                if ref['kind']!='decision':continue
                d=self.store.resolve(ref);pending.extend(d['basis'].values())
                # Migration preserves approvals without common subject/evaluation
                # bindings. They cannot supply a saved PASS; use live checks.
                if d.get('sourceClass')=='historical' and d.get('subjectRef') is None and 'evaluationRefs' not in d:continue
                d=self._saved_decision(ref)
                if d['stage'] in GATES and self.basis_current(ref):decisions.append(d)
            cache[basis_key]=decisions;self._saved_condition_bases=cache
        matched=False
        for d in cache[basis_key]:
            if not GATES.index(condition['due'])<=GATES.index(d['stage'])<GATES.index(subject['stage']):continue
            for c in d['conditions']:
                if c!=condition or c['applicability']['state']!='applies':continue
                check(c['conditionDigest']==ds.digest({k:v for k,v in c.items() if k!='conditionDigest'}),
                      '/conditions','intact saved condition definition')
                for row in d.get('conditionResults',[]):
                    r,performer=row['result'],row['performer']
                    if (r,performer)!=selected or r['conditionId']!=c['conditionId'] or r['conditionDigest']!=c['conditionDigest'] or r['result']!='PASS':continue
                    role=performer.get('role') if isinstance(performer,dict) else performer
                    person=actor_key(performer) if isinstance(performer,dict) and 'participantId' in performer else None
                    if c['assessor'] not in (role,person,performer.get('participantId') if isinstance(performer,dict) else None):continue
                    evidence=[self._saved_evidence(x) for x in r.get('evidenceRefs',[])]
                    if any(x['target'] for x in evidence):
                        from .project_target_binding import resolve
                        resolve(self.d)
                    mode=c.get('evidenceMode');cls='host-observation' if mode=='observed-result' else 'operator-result'
                    if mode in ('observed-result','operator-use'):
                        ds.need(any(x['sourceClass']==cls for x in evidence),'EVIDENCE_CONTENT_UNVERIFIED')
                    matched=True
        return matched

    def _participant_snapshot(self):
        # Caller retains the existing Registry lock through read/effect. Never
        # retain a qualification decision across Registry generations.
        registered,raw=self.registry.load()
        if getattr(self,'_participant_raw',None)!=raw or not hasattr(self,'_participant_cache'):
            self._participant_raw=raw;self._participant_cache={}
        return registered,self._participant_cache

    def _saved_evaluator_valid(self,e):
        """A stored result survives ordinary replacement, not explicit revoke."""
        stage=self.store.resolve(e['subjectRef'])['stage']
        try:
            registered,cache=self._participant_snapshot();writer=e['writer']
            for field in ('installationId','participantId'):ds.uid(writer[field])
            for field in ('authorizationRevision','credentialRevision'):ds.integer(writer[field])
            kind=e['evaluationKind']
            role={'independent-review':'reviewer','strategy-feedback':'strategy',
                  'a-check':'author','b-check':'author'}.get(kind)
            if role is None or writer['role']!=role or kind=='a-check' and stage!='plan' or kind=='b-check' and stage!='completion':return False
            pid=writer['participantId'];p=registered['participants'].get(pid)
            if registered['installationId']!=writer['installationId'] or not p or p['authorizationRevision']<writer['authorizationRevision']:return False
            key=('revoke-cutoff',pid)
            if key not in cache:
                cutoff=0
                for op in registered['operations'].values():
                    rows=op['result']['participants']
                    if not isinstance(rows,list):return False
                    for row in rows:
                        if not isinstance(row,dict) or 'participantId' not in row:return False
                        if row['participantId']!=pid:continue
                        ds.integer(row['authorizationRevision'])
                        if row.get('status') not in ('active','revoked'):return False
                        if row['status']=='revoked':cutoff=max(cutoff,row['authorizationRevision'])
                cache[key]=cutoff
            return writer['authorizationRevision']>=cache[key]
        except (ds.DraftError,KeyError,TypeError,AttributeError):return False

    def _replacement_chain(self,registered,origin):
        """Return the role and origin's pre-replacement revision, or no grant."""
        people=registered['participants'];current=self.context.participant;role=self.context.role
        chain=[];seen=set()
        while current!=origin:
            if current in seen or len(seen)>=4096:return None
            seen.add(current);p=people.get(current)
            if not p or p.get('role')!=role or not p.get('replaces'):return None
            prior=p['replaces'];old=people.get(prior)
            if not old or old.get('role')!=role:return None
            matches=[]
            for op in registered['operations'].values():
                metadata=op.get('metadata',{});entry=metadata.get(current,{})
                if entry.get('before','missing') is not None:continue
                after=entry.get('after',{});previous=metadata.get(prior,{})
                before=previous.get('before') or {};retired=previous.get('after') or {}
                if after.get('replaces')!=prior:continue
                rows=op.get('result',{}).get('participants',[])
                relevant=[r for r in rows if isinstance(r,dict) and r.get('participantId') in (current,prior)]
                start=before.get('authorizationRevision');end=retired.get('authorizationRevision');born=after.get('authorizationRevision')
                if any(type(v) is not int for v in (start,end,born)) or not 0<start<end or born<1:continue
                old_revs=[r.get('authorizationRevision') for r in relevant if r.get('participantId')==prior]
                new_revs=[r.get('authorizationRevision') for r in relevant if r.get('participantId')==current]
                # One missing old result row is the implicit replaces effect.
                # All explicit changes, including same-batch role changes, must
                # be accounted for; final before/after roles alone are not proof.
                if any(type(v) is not int for v in old_revs+new_revs):continue
                if (len(set(old_revs))!=len(old_revs) or len(old_revs)!=end-start-1
                    or any(not start<v<=end for v in old_revs)
                    or len(new_revs)!=born or sorted(new_revs)!=list(range(1,born+1))):continue
                if (after.get('role')==before.get('role')==retired.get('role')==role
                    and retired.get('status')=='revoked'
                    and all(r.get('role')==role for r in relevant)):
                    matches.append(before['authorizationRevision'])
            if len(matches)!=1:return None
            chain.append((prior,matches[0]));current=prior
        if not chain:return None
        # A second active descendant is ambiguous even when its own metadata is
        # incomplete. Do not choose a branch by creation time or display name.
        active=[]
        for pid,p in people.items():
            if p.get('status')!='active':continue
            node=pid;visited=set()
            while node and node not in visited and len(visited)<4096:
                if node==origin:
                    active.append(pid);break
                visited.add(node);node=people.get(node,{}).get('replaces')
        if active!=[self.context.participant]:return None
        return role,chain[-1][1]

    def _single_recorded_role(self,registered,pid,until):
        """Prove one role from enrollment to replacement, including batch rows."""
        intervals=[]
        for op in registered['operations'].values():
            entry=op.get('metadata',{}).get(pid)
            if not entry:continue
            before=entry.get('before');after=entry.get('after') or {}
            end=after.get('authorizationRevision');start=0 if before is None else before.get('authorizationRevision')
            if type(start) is not int or type(end) is not int or end<=start:return None
            if start>=until:continue
            if end>until:return None
            rows=[r for r in op.get('result',{}).get('participants',[]) if r.get('participantId')==pid]
            if len(rows)!=end-start or sorted(r.get('authorizationRevision') for r in rows)!=list(range(start+1,end+1)):return None
            roles={after.get('role'),*(r.get('role') for r in rows)}
            if before is not None:roles.add(before.get('role'))
            if len(roles)!=1 or None in roles:return None
            intervals.append((start,end,next(iter(roles))))
        revision=0;role=None
        for start,end,value in sorted(intervals):
            if start!=revision or role is not None and value!=role:return None
            revision=end;role=value
        return role if revision==until else None

    def _slot_recorded_role(self,work,slot,pid,registered,until):
        if slot=='creator':return work['creator'].get('role')
        assigned=work.get(slot);origin=work;seen=set()
        while origin.get('parentRef'):
            ref=origin['parentRef'];key=ds.digest(ref)
            if (key in seen or len(seen)>=4096 or ref['kind']!='work'
                or ref['id']!=work['id'] or ref['revision']!=origin['revision']-1):return None
            seen.add(key);parent=self.store.resolve(ref)
            if parent.get('id')!=work['id'] or parent.get('revision')!=ref['revision']:return None
            if parent.get(slot)!=assigned:break
            origin=parent
        else:
            if origin.get('revision')!=1:return None
        writer=origin.get('provenance',{})
        if writer.get('installationId')==registered['installationId'] and writer.get('participantId')==pid:
            return writer.get('role')
        return self._single_recorded_role(registered,pid,until)

    def _work_successor(self,work,slot):
        if not self.registry or not self.context:return False
        try:
            registered,cache=self._participant_snapshot()
            if registered['installationId']!=self.context.installation:return False
            # This extension never grants stale callers an otherwise unavailable
            # right; the route's ordinary authentication remains mandatory too.
            self.registry.verify(self.context)
            holder=actor_key(work['creator']) if slot=='creator' else work.get(slot)
            if not isinstance(holder,str):return False
            if ':' in holder:
                installation,pid=holder.split(':',1)
                if installation!=registered['installationId']:return False
            else:pid=holder
            ds.uid(pid)
            key=('chain',pid,self.context.participant,self.context.role)
            if key not in cache:cache[key]=self._replacement_chain(registered,pid)
            chain=cache[key]
            if not chain:return False
            key=('slot',work['id'],work['revision'],slot,pid,chain[1])
            if key not in cache:cache[key]=self._slot_recorded_role(work,slot,pid,registered,chain[1])
            return cache[key]==chain[0]
        except (KeyError,TypeError,AttributeError,ValueError):return False
        except ds.DraftError as exc:
            from .project_work_store import IntegrityError,RecordUnavailable
            if isinstance(exc,(IntegrityError,RecordUnavailable)):raise
            return False


    def work(self, p):
        if 'batch' in p:return [self.work(x) for x in p['batch']]
        old_work=None
        if 'workRef' not in p:
            self.content(p['content'])
            source=p.get('sourceKey')
            check(not source or self.store.lookup('work-source',source) is None,'/payload/sourceKey','unique sourceKey; update existing work','WORK_EXISTS')
            w=dict(copy.deepcopy(p),id=uid(),revision=1,parentRef=None,creator=self.writer,state='pending',eventRefs=[],
                   createdAt=now(),updatedAt=now(),provenance=self.writer)
        else:
            ref=p['workRef'];w=copy.deepcopy(self.store.resolve(ref));old_work=copy.deepcopy(w)
            check(self.m['workHeads'].get(ref['id'])==ref and p.get('expectedWorkRevision',ref['revision'])==ref['revision'],
                  '/payload/workRef','current work revision','STALE')
            check(ref['revision']<4096,'/payload/workRef','at most 4096 events','SIZE_LIMIT')
            a=p['action'];state=w['state'];creator=actor_key(w['creator'])==self.actor or self._work_successor(w,'creator')
            assigned=w.get('assignee') in (self.actor,self.context.participant,self.context.role) or self._work_successor(w,'assignee')
            confirmer=(w.get('confirmer') in (self.actor,self.context.participant,self.context.role) or self._work_successor(w,'confirmer')) if w.get('confirmer') else creator
            permitted = creator if a in ('edit','withdraw') else (creator or self.context.role=='strategy') if a=='assign' else confirmer if a=='confirm' else (creator or confirmer) if a=='reopen' else (creator or assigned) if a in ('block','resume') else assigned
            check(permitted,'/payload/action','authenticated creator/assignee/confirmer for this action','ROLE_DENIED')
            check(state!='withdrawn' or a=='withdraw','/payload/action','non-withdrawn work')
            changes=p.get('changes',{})
            check(not changes or a in ('edit','assign'),'/payload/changes','changes only for edit/assign')
            if a=='edit':w.update(changes)
            elif a=='assign':
                check(set(changes)=={'assignee'} and p.get('reason'),'/payload/changes','assignee and reason only')
                w.update(changes)
            elif a=='accept':
                check(state=='pending','/payload/action','pending work');w.update(state='accepted',assignee=self.actor)
            elif a=='report':
                check(state in ('accepted','blocked','reported') and p.get('reason'),'/payload/action','accepted work and report')
                w.update(state='reported',answer=p['reason'],answerProvenance=self.writer,reportedResults=self.reported_results(p['reason']))
            elif a=='confirm':
                check(state=='reported','/payload/action','reported work');w.update(state='confirmed',confirmation=p.get('reason'),confirmationProvenance=self.writer,confirmedResults=self.reported_results(p['reason']) if p.get('reason') else [])
            elif a=='block':
                check(p.get('reason'),'/payload/reason','block reason');w.update(previousState=state,state='blocked',blockReason=p['reason'])
            elif a=='resume':
                check(state=='blocked' and w.get('previousState') in ('pending','accepted','reported'),'/payload/action','known prior state')
                w['state']=w.pop('previousState')
            elif a=='reopen':
                check(state in ('reported','confirmed') and p.get('reason'),'/payload/action','reason and reported/confirmed work');w['state']='accepted' if w.get('assignee') else 'pending'
            elif a=='withdraw':
                check(p.get('reason'),'/payload/reason','withdrawal reason');w.update(state='withdrawn',withdrawal=p['reason'])
            w.update(revision=ref['revision']+1,parentRef=ref,eventRefs=[ref],updatedAt=now(),provenance=self.writer)
        for c in w.get('conditions',[]):
            c.setdefault('conditionId',uid());self.content(c['requirement'])
            for name in ('sourceRef',):
                if c.get(name):self.store.resolve(c[name])
            if c['applicability'].get('reason'):self.content(c['applicability']['reason'])
            if c['applicability'].get('sourceRef'):self.store.resolve(c['applicability']['sourceRef'])
        check(len({c['conditionId'] for c in w.get('conditions',[])})==len(w.get('conditions',[])),'/payload/conditions','unique conditionId')
        for r in w.get('relatedRefs',[]):self.store.resolve(r)
        if w.get('sourceKey'):
            check(self.store.lookup('work-source',w['sourceKey']) in (None,w['id']),'/payload/sourceKey','unique sourceKey','WORK_EXISTS')
        ref=self.store.record('work',w);self.m['workHeads'][ref['id']]=ref;self.store.index_work(w,old_work)
        if w.get('sourceKey') and self.m['migration']:
            pending=[x for x in self.m['migration']['unclassified'] if x['sourceKey']==w['sourceKey']]
            if pending:
                self.m['migration']['mappings'][w['sourceKey']]=ref
                self.m['migration']['unclassified']=[x for x in self.m['migration']['unclassified'] if x not in pending]
        return ref

    def reported_results(self,reason):
        """Optional typed results in the same answer Content; prose needs none."""
        value=self.document_content(reason)
        if isinstance(value,str):
            try:value=ds.decode(value.encode('utf-8'),16*1024*1024)
            except ds.DraftError:return []
        if not isinstance(value,dict) or 'conditionResults' not in value:return []
        from .project_protocol import validate_shape
        validate_shape(value['conditionResults'],schema.array(schema.RESULT),'/reason/conditionResults')
        for result in value['conditionResults']:
            if result.get('reason'):self.content(result['reason'])
            for ref in result.get('evidenceRefs',[]):self.store.resolve(ref)
        return copy.deepcopy(value['conditionResults'])

    def condition_work(self,stage):
        ids=set()
        for scope in (GATES if stage in GATES else (stage,)):
            ids.update(self.store.lookup('condition-work',scope) or [])
        return [self.m['workHeads'][wid] for wid in sorted(ids) if wid in self.m['workHeads']]

    def conditions(self, stage):
        result={}
        # Preserve definitions adopted by upper decisions even after withdrawal/edit.
        parent=PREVIOUS.get(stage)
        if parent and self.m['decisionRefs'].get(parent):
            for c in self.store.resolve(self.m['decisionRefs'][parent]).get('conditions',[]):result[c['conditionId']]=c
        for ref in self.condition_work(stage):
            w=self.store.resolve(ref)
            scope=w.get('scope',{});scoped_stage=scope.get('stage')
            if not (scoped_stage==stage or (stage in GATES and scoped_stage in GATES)) or not w.get('conditions'):continue
            if scope.get('outcomeRef') and scope['outcomeRef']!=self.m['decisionRefs'].get('outcome'):continue
            if scope.get('subjectRef'):
                target=self.store.resolve(scope['subjectRef'])
                if target.get('stage')!=scoped_stage:continue
                if target.get('outcomeRef')!=self.m['decisionRefs'].get('outcome'):continue
            if w['state']=='withdrawn':continue
            for original in w['conditions']:
                c=dict(original,scope=w['scope']);c['conditionDigest']=ds.digest(c)
                old=result.get(c['conditionId'])
                check(old is None or old['conditionDigest']==c['conditionDigest'],'/conditions','approved definitions cannot be relaxed','BASIS_REVISION_REQUIRED')
                result[c['conditionId']]=c
        return sorted(result.values(),key=lambda c:c['conditionId'])

    def basis_current(self,ref,seen=None):
        seen=set() if seen is None else set(seen)
        if ds.digest(ref) in seen or len(seen)>=32:return False
        seen.add(ds.digest(ref));body=self.store.resolve(ref)
        if body.get('stage')=='outcome':
            from .project_work_outcome import status
            return ref==self.m['decisionRefs'].get('outcome') and status(self)['current']
        for name,basis in body.get('basis',{}).items():
            current=self.m['domainRefs'].get(name) if name in ('matrix','assessment') else self.m['decisionRefs'].get(name)
            if basis!=current:return False
            if basis and basis['kind']=='decision' and not self.basis_current(basis,seen):return False
        return True

    def material_contributors(self,ref,seen=None):
        seen=set() if seen is None else set(seen)
        check(len(seen)<64 and ds.digest(ref) not in seen,'/documents','bounded acyclic provenance')
        seen.add(ds.digest(ref));body=self.store.resolve(ref);result=set(body.get('contributors',[]))
        if body.get('sourceClass')=='agent-material' and body.get('provenance'):result.add(actor_key(body['provenance']))
        content=body.get('content')
        if isinstance(content,dict) and 'ref' in content:result.update(self.material_contributors(content['ref'],seen))
        return result

    def submit(self,p):
        if p.get('action')=='withdraw':return self.withdraw(p)
        stage=p['stage'];check(self.context.role==AUTHOR[stage],'/payload/stage','authorized stage author','ROLE_DENIED')
        for work in p.get('workChanges',[]):self.work(work)
        adopted=[*p.get('adoptedMaterials',[]),*[self.material(x) for x in p.get('materials',[])]]
        documents={}
        for name,c in p['documents'].items():
            self.content(c);documents[name]=c if 'ref' in c else dict(ref=self.material(dict(content=c)))
            self.require_record(documents[name]['ref'],'/documents/'+name.replace('~','~0').replace('/','~1')+'/ref')
        check(bool(documents),'/payload/documents','at least one document')
        required=schema.REQUIRED_DOCUMENTS[stage]
        check(set(required)<=documents.keys(),'/payload/documents','required documents: '+', '.join(required))
        for i,ref in enumerate(adopted):self.require_record(ref,'/adoptedMaterials/'+str(i))
        basis={}
        parent=PREVIOUS.get(stage)
        if parent:
            ref=self.m['decisionRefs'].get(parent)
            check(ref is not None,'/basis/'+parent,'current approved upstream basis','BASIS_REQUIRED')
            check(self.basis_current(ref),'/basis/'+parent,'unchanged approved upstream basis','BASIS_REVISION_REQUIRED')
            basis[parent]=ref
        if stage in ('matrix-revision','assessment','feedback') or (stage=='outcome' and 'matrix' in p['documents']):
            for name in ('matrix','assessment'):
                if self.m['domainRefs'].get(name):basis[name]=self.m['domainRefs'][name]
        if stage=='outcome':
            from .project_work_outcome import content as outcome_content, basis as outcome_basis
            probe=dict(documents=documents,adoptedMaterials=adopted)
            value=outcome_content(self,probe);accepted=outcome_basis(self,value,probe)
            if value['origin']['type']=='matrix':
                basis.update(matrix=accepted['matrixRef'],assessment=accepted['assessmentRef'])
        oldref=self.m['subjectHeads'].get(stage);old=self.store.resolve(oldref) if oldref else None
        contributors=set((old or {}).get('contributors',[]));contributors.add(self.actor)
        for ref in basis.values():contributors.update(self.store.resolve(ref).get('contributors',[]))
        for content in documents.values():contributors.update(self.material_contributors(content['ref']))
        semantic=dict(contractVersion=1,projectId=self.store.project,stage=stage,
            outcomeRef=self.m['decisionRefs'].get('outcome') if stage in (*GATES,'feedback') else None,roundId=p.get('roundId'),basis=basis,
            documents=documents,adoptedMaterials=sorted(adopted,key=ds.digest),conditions=self.conditions(stage),
            contributors=sorted(contributors),lineageUnknown=bool((old or {}).get('lineageUnknown') or any(self.store.resolve(r).get('lineageUnknown') for r in basis.values())),ruleSetRef=ds.digest(rule_set()))
        if oldref and oldref['digest']==ds.digest(semantic):return oldref
        required=self.required_prior(oldref) if oldref else None
        body=dict(semantic,id=oldref['id'] if oldref else uid(),revision=oldref['revision']+1 if oldref else 1,
            previousSubjectRef=oldref,requiredPriorEvaluationRef=required,createdAt=now(),provenance=self.writer)
        from .project_work_domain import prepare
        try:prepare(self,stage,body,self.d.document)
        except ds.DraftError:raise
        except (ValueError,KeyError,TypeError):check(False,'/payload/documents','valid domain content and current Cell identities')
        ref=self.store.record('subject',body,semantic=semantic);self.m['subjectHeads'][stage]=ref
        for key in list(self.m['evaluationHeads']):
            if key.startswith(stage+':'):del self.m['evaluationHeads'][key]
        return ref

    def withdraw(self, p):
        ref=p['subjectRef'];body=self.store.resolve(ref);stage=body.get('stage')
        check(ref['kind']=='subject' and stage in AUTHOR and self.context.role==AUTHOR[stage],
              '/subjectRef','stage author only','ROLE_DENIED')
        check(self.m['subjectHeads'].get(stage)==ref and body.get('action')!='withdraw',
              '/subjectRef','current unwithdrawn proposal','STALE')
        adopted=self.m['decisionRefs'].get(stage)
        check(not adopted or self.store.resolve(adopted)['subjectRef']!=ref,
              '/subjectRef','unadopted proposal only')
        self.content(p['reason'])
        semantic={k:v for k,v in body.items() if k not in ('id','revision','createdAt','previousSubjectRef','requiredPriorEvaluationRef','provenance')}
        semantic.update(action='withdraw',withdrawReason=p['reason'],previousSubjectRef=ref,provenance=self.writer)
        value=dict(semantic,id=ref['id'],revision=ref['revision']+1,createdAt=now(),
                   requiredPriorEvaluationRef=self.required_prior(ref))
        result=self.store.record('subject',value,semantic=semantic)
        self.m['subjectHeads'][stage]=result
        for k in list(self.m['evaluationHeads']):
            if k.startswith(stage+':'):del self.m['evaluationHeads'][k]
        return result

    def evaluation_key(self, subject, kind):return ds.digest(dict(subject=subject,kind=kind))

    def latest(self, subject, kind='independent-review'):
        return self.store.lookup('evaluation-head',dict(subject=subject,kind=kind)) or self.m['evaluationHeads'].get(self.evaluation_key(subject,kind))

    def required_prior(self, subject):
        ref=self.latest(subject)
        if ref:
            body=self.store.resolve(ref)
            version=body.get('reviewContractVersion',1)
            if type(version) is not int or version not in (1,2,3):
                from .project_work_store import IntegrityError
                raise IntegrityError('INVALID_STATE',
                    'Stored evaluation /reviewContractVersion is invalid or unsupported; Core repair is required, not payload correction.')
            if self.store.resolve(subject)['stage'] in GATES and body.get('conditionDefinitionReview',{}).get('verdict') in ('FAIL','REVIEW_REQUIRED','UNKNOWN','NOT_RUN'):
                return ref
            if body.get('verdict')=='PASS':
                # Preserve already closed historical dispositions. New reviews
                # are checked from their immutable facts and recorded defects,
                # not current admission or the saved bool. Later basis/rule/
                # dependency changes must not reopen a completed disposition.
                closed=(body.get('usableForClearance') if version<2
                        else not self.evaluation_issues(subject,body,current=False))
                return None if closed else body.get('requiredPriorEvaluationRef')
            return ref
        return self.store.resolve(subject).get('requiredPriorEvaluationRef')

    def condition_review(self, subject, evaluation=None, evaluation_ref=None, *, current=True, resolver=None):
        """One derived contract for saving, reading and native admission."""
        s=self.store.resolve(subject);e=evaluation or {};review=e.get('conditionDefinitionReview')
        required=s['stage'] in GATES and e.get('evaluationKind','independent-review')=='independent-review'
        issues=[]
        def need(ok,field,message):
            if not ok:issues.append(dict(path='/conditionDefinitionReview'+field,message=message))
        if required:
            need(e.get('subjectRef',subject)==subject,'','Reviewer: evaluate this exact subjectRef')
            need(review is not None,'','Reviewer: read submission_read and save conditionDefinitionReview, including a justified empty set')
            if review is not None:
                need(review.get('verdict')=='PASS','/verdict','Reviewer: condition definitions are not PASS')
                need(review.get('conditionsDigest')==ds.digest(s['conditions']),'/conditionsDigest','Reviewer: use the conditionsDigest returned for this subject')
                need('reason' in review,'/reason','Reviewer: reference the condition-definition judgment in the review report')
                if 'reason' in review:
                    reason=review['reason']
                    try:
                        value=self.document_content(reason,resolver=resolver)
                        need(bool(value.strip()) if isinstance(value,str) else bool(value),'/reason','Reviewer: nonempty resolved reason required')
                    except ds.DraftError as exc:
                        from .project_work_store import unavailable
                        if current:raise
                        diagnostic=unavailable(exc,'/conditionDefinitionReview/reason')
                        issues.append(dict(diagnostic,message='Review reason unavailable or changed'))
                    if current and 'ref' in reason:issues.extend(self.reference_issues(reason['ref'],'/conditionDefinitionReview/reason/ref'))
        return dict(readContract=READ_CONTRACT,required=required,reviewContractVersion=REVIEW_CONTRACT_VERSION,
                    conditionsDigest=ds.digest(s['conditions']),evaluationRef=evaluation_ref,
                    declaredVerdict=review.get('verdict') if review else None,satisfied=not issues,issues=issues)

    def subject_binding_issues(self, subject):
        s=self.store.resolve(subject);issues=[]
        if s.get('action')=='withdraw' or self.m['subjectHeads'].get(s['stage'])!=subject:issues.append(dict(path='/subjectRef',message='Not current subject'))
        for stage,ref in s['basis'].items():
            if s['stage']=='outcome' and stage in ('matrix','assessment'):continue
            if (self.m['domainRefs'].get(stage) if stage in ('matrix','assessment') else self.m['decisionRefs'].get(stage))!=ref:issues.append(dict(path='/basis',message='Upstream basis changed'))
            elif ref['kind']=='decision' and not self.basis_current(ref):issues.append(dict(path='/basis',message='Upstream decision belongs to an older basis'))
        try:
            if self.conditions(s['stage'])!=s['conditions']:issues.append(dict(path='/conditions',message='pendingBasisChange'))
        except ds.DraftError as exc:
            from .project_work_store import IntegrityError, RecordUnavailable
            if isinstance(exc,(IntegrityError,RecordUnavailable)):raise
            issues.append(dict(path='/conditions',message='pendingBasisChange'))
        for i,ref in enumerate(s['adoptedMaterials']):
            issues.extend(self.reference_issues(ref,'/adoptedMaterials/'+str(i),binding=True))
        for name,c in s['documents'].items():
            issues.extend(self.reference_issues(c['ref'],'/documents/'+name.replace('~','~0').replace('/','~1')+'/ref',binding=True))
        return issues

    def evaluation_eligibility(self, ref):
        e=self.store.resolve(ref);subject=e['subjectRef']
        if 'planAgreement' in e:
            return dict(readContract=READ_CONTRACT, currentness='agreement-record',
                        usableForClearance=False, issues=[])
        body=self.store.resolve(subject)
        impact=(change_impact.assessment(self,subject,body,e,ref) if change_impact.applies(body,e) else None)
        issues=self.evaluation_issues(subject,e,impact=impact)+self.subject_binding_issues(subject)
        if self.latest(subject,e['evaluationKind'])!=ref:issues.append(dict(path='/evaluationRef',message='Not current evaluation'))
        if self.registry and not self._saved_evaluator_valid(e):
            issues.append(dict(path='/writer',message='Saved evaluator qualification unverified or explicitly revoked'))
        result=dict(readContract=READ_CONTRACT,reviewContractVersion=REVIEW_CONTRACT_VERSION,currentness='checked',usableForClearance=not issues,
                    issues=issues,conditionDefinitionReview=self.condition_review(subject,e,ref))
        if impact is not None:result['changeImpact']=impact
        return result

    def evaluate(self,p):
        from .project_protocol import validate_shape
        schema.validate_evaluation_fields(p)
        validate_shape(p,schema.PAYLOADS['evaluation_save'],'/payload')
        if 'planAgreement' in p:
            return agreement.record(self, p)
        subject=p['subjectRef'];s=self.store.resolve(subject);kind=p['evaluationKind']
        check(subject['kind']=='subject','/payload/subjectRef','subject ref')
        allowed=(self.context.role=='reviewer' if kind=='independent-review' else self.context.role=='strategy' if kind=='strategy-feedback' else self.context.role=='author' and s['stage']==('plan' if kind=='a-check' else 'completion'))
        check(allowed,'/payload/evaluationKind','authorized evaluator and stage','ROLE_DENIED')
        if 'changeImpact' in p:
            check(change_impact.applies(s,p),'/payload/changeImpact','P/D/I/C independent-review only')
            change_impact.validate_input(self,p['changeImpact'])
        plan_evaluation=s['stage']=='plan' and kind in ('a-check','independent-review')
        check('planAgreementBindingRef' not in p or plan_evaluation,'/payload/planAgreementBindingRef','Plan A-check or independent-review only')
        if plan_evaluation and p.get('verdict')=='PASS':
            agreement_issues = agreement.issues(self, subject, s, dict(p, writer=self.writer))
            if agreement_issues:
                issue = agreement_issues[0]
                require(False, issue['path'], 'plan-agreement', issue['message'], 'BASIS_REQUIRED')
        if 'conditionDefinitionReview' in p:
            check(s['stage'] in GATES and kind=='independent-review','/payload/conditionDefinitionReview','P/D/I/C independent-review only')
            if 'reason' in p['conditionDefinitionReview']:
                try:
                    value=self.document_content(p['conditionDefinitionReview']['reason'])
                    check(bool(value.strip()) if isinstance(value,str) else bool(value),'/payload/conditionDefinitionReview/reason','nonempty resolved Content')
                except ds.DraftError as exc:
                    check(False,'/payload/conditionDefinitionReview/reason','available nonempty Content with valid selector',exc.code)
        self.content(p['judgment'])
        for ref in [*p.get('observationRefs',[]),*p.get('evidenceRefs',[])]:self.store.resolve(ref)
        for row in p.get('conditionResults',[]):
            if row.get('reason'):self.content(row['reason'])
            for ref in row.get('evidenceRefs',[]):self.store.resolve(ref)
        previous=self.latest(subject,kind);prior=self.required_prior(subject) if kind=='independent-review' else None
        same_writer=bool(previous and actor_key(self.store.resolve(previous)['writer'])==self.actor)
        body=dict(p,id=previous['id'] if same_writer else uid(),revision=previous['revision']+1 if same_writer else 1,
            writer=self.writer,createdAt=now(),previousEvaluationRef=previous,requiredPriorEvaluationRef=prior,
            ruleSetRef=s['ruleSetRef'],reviewContractVersion=REVIEW_CONTRACT_VERSION)
        body.setdefault('verdict','UNKNOWN')
        issues=self.evaluation_issues(subject,body)+self.subject_binding_issues(subject)
        body['usableForClearance']=not issues;body['issues']=issues
        ref=self.store.record('evaluation',body);self.store.remember('evaluation-head',dict(subject=subject,kind=kind),ref)
        if self.m['subjectHeads'].get(s['stage'])==subject:self.m['evaluationHeads'][s['stage']+':'+kind]=ref
        return dict(readContract=READ_CONTRACT,evaluationRef=ref,usableForClearance=not issues,issues=issues)

    def evaluation_issues(self, subject, e, *, current=True, impact=None):
        s=self.store.resolve(subject)
        # A recorded evaluation defect cannot become a historical disposition
        # merely because a missing dependency has since returned. Subject
        # currentness is separate: it is always checked for new admission.
        # Typed subject-binding diagnostics now identify a document/material child.
        # They retain the old /documents historical treatment; review defects do not.
        issues=[] if current else [i for i in e.get('issues',[])
            if i['path'] not in ('/subjectRef','/basis','/conditions','/documents','/adoptedMaterials')
            and not i['path'].startswith(('/documents/','/adoptedMaterials/'))]
        legacy_issue=None
        if current and e.get('usableForClearance') is False:
            legacy_messages={'Dependency unavailable or changed','Review reason dependency unavailable or changed','Rule dependency unavailable'}
            if any(not all(k in i for k in ('code','checkPurpose','ref')) and
                   (i.get('path')=='/documents' or i.get('message') in legacy_messages) for i in e.get('issues',[])):
                issue=self.reference_issue(subject,'/evaluationRef','LEGACY_REVIEW_REASSESSMENT_REQUIRED','record')
                issue['recovery']['nextActor']={'a-check':'author','b-check':'author','strategy-feedback':'strategy'}.get(e.get('evaluationKind'),'reviewer')
                legacy_issue=issue
        cache={}
        def saved(ref):
            key=ds.digest(ref)
            if key not in cache:cache[key]=self.store.resolve(ref)
            return cache[key]
        def unavailable_issue(exc,path):
            from .project_work_store import unavailable
            issue=unavailable(exc,path)
            issues.append(dict(issue,message='Saved review reference unavailable or changed'))
        def content(c,path):
            try:
                value=self.content(c,resolver=None if current else saved)
                if current and 'ref' in c:issues.extend(self.reference_issues(c['ref'],path+'/ref'))
                return value
            except ds.DraftError as exc:
                if current:raise
                unavailable_issue(exc,path)
        def dependency(ref,*,purpose='evidence',path='/evidenceRefs'):
            if current:
                dep=dict(self.dependency(ref,purpose=purpose),body=saved(ref))
                issues.extend(dict(i,path=path+i['path']) for i in dep['issues'])
                return dep
            try:
                body=saved(ref)
                return dict(available=True,body=body,sourceClass=body.get('sourceClass'),provenance=body.get('provenance'))
            except ds.DraftError as exc:
                unavailable_issue(exc,'/evidenceRefs')
                return dict(available=False,body={})
        def need(ok,path,message):
            if not ok:issues.append(dict(path=path,message=message))
        version=e.get('reviewContractVersion',1)
        valid_version=type(version) is int and version in (1,2,3)
        need(valid_version,'/reviewContractVersion','Stored evaluation contract version is invalid or unsupported; Core repair is required')
        if valid_version and version==3:
            need('crossInstallationDeclaration' not in e,'/crossInstallationDeclaration',
                 'Stored contract 3 evaluation contains a retired declaration; Core repair is required')
        need(e['verdict']=='PASS','/verdict','PASS is not established')
        if legacy_issue is not None:issues.append(legacy_issue)
        if current:
            content(e['judgment'],'/judgment')
            for i,ref in enumerate(e.get('evidenceRefs',[])):dependency(ref,path='/evidenceRefs/'+str(i))
            if (s['stage']=='plan' and e['evaluationKind'] in ('a-check','independent-review')
                    and e['verdict']=='PASS' and agreement.fixed(self).get('subjectRef')!=subject):
                issues.extend(agreement.issues(self, subject, s, e))
        if e['evaluationKind']!='independent-review':return issues
        # Historical disposition uses the defects recorded at the time, not
        # a later admission policy or today's comparison and evidence state.
        if current and change_impact.applies(s,e):
            if impact is None:impact=change_impact.assessment(self,subject,s,e)
            issues.extend(impact['issues'])
        issues+=self.condition_review(subject,e,current=current,resolver=None if current else saved)['issues']
        writer=actor_key(e['writer'])
        need(writer not in s['contributors'],'/writer','Reviewer contributed to the subject')
        for field in ('nonContribution','reviewScope','limits'):
            need(field in e,'/'+field,'Independent judgment must describe '+field)
            if field in e:content(e[field],'/'+field)
        if valid_version and version<3:
            cross=s.get('lineageUnknown') or any(k.split(':')[0]!=e['writer']['installationId'] for k in s['contributors'])
            declaration=e.get('crossInstallationDeclaration',{})
            if declaration:
                from .project_cross_installation import schema as declaration_schema
                from .project_protocol import validate_shape
                validate_shape(declaration,declaration_schema())
            if cross:
                need(declaration.get('contribution')=='none' and bool(declaration.get('reason','').strip()),'/crossInstallationDeclaration','Legacy evaluation requires its original explicit non-contribution declaration; registration is not proof')
            need(not set(declaration.get('knownParticipantKeys',[])) & set(s['contributors']),'/crossInstallationDeclaration','Known contribution cannot be removed by re-registration')
        obs=e.get('observationRefs',[])
        own=[]
        for i,ref in enumerate(obs):
            dep=dependency(ref,purpose='observation',path='/observationRefs/'+str(i))
            body=dep['body']
            relevant=[subject,*s['adoptedMaterials'],*[x['ref'] for x in s['documents'].values()]]
            if dep['available'] and dep.get('sourceClass')=='host-observation' and dep.get('provenance') and actor_key(dep['provenance'])==writer and (ref in relevant or any(r in relevant for r in body.get('observedRefs',[]))):own.append(ref)
        need(bool(own),'/observationRefs','At least one available observation by this reviewer')
        judgments={r['ruleId']:r for r in e.get('ruleResults',[])}
        # Historical required-Rule completeness was checked at save and any
        # defect is retained above. Recheck the stored judgments, without
        # imposing a later Rule Set on an already completed disposition.
        rules=rule_set()['rules'] if current else [dict(id=k) for k in judgments]
        need(len(judgments)==len(e.get('ruleResults',[])),'/ruleResults','Duplicate Rule result')
        for rule in rules:
            row=judgments.get(rule['id'])
            need(row is not None and row['verdict']=='PASS','/ruleResults/'+rule['id'],'Rule is not PASS')
            if row:
                content(row['reason'],'/ruleResults/'+rule['id']+'/reason')
                for i,ref in enumerate(row.get('observationRefs',[])):
                    dep=dependency(ref,purpose='observation',path='/ruleResults/'+str(e['ruleResults'].index(row))+'/observationRefs/'+str(i))
                    if not current:need(dep['available'],'/ruleResults/'+rule['id'],'Rule dependency unavailable')
        need(s['ruleSetRef']==(ds.digest(rule_set()) if current else e.get('ruleSetRef')),'/ruleSetRef','Matching Rule Set required')
        if s['stage'] in ('design','implementation'):need(e.get('technical')=='PASS','/technical','Technical PASS required')
        prior=e.get('requiredPriorEvaluationRef')
        if prior:
            disposition=e.get('priorDisposition',{})
            need(disposition.get('evaluationRef')==prior and bool(disposition.get('explanation')),
                 '/priorDisposition','Reference the fixed requiredPriorEvaluationRef, not the latest unfinished evaluation')
            if disposition.get('explanation'):content(disposition['explanation'],'/priorDisposition/explanation')
        if not current:
            for ref in [*obs,*e.get('evidenceRefs',[])]:need(dependency(ref)['available'],'/evidenceRefs','Dependency unavailable or changed')
        results={}
        for basis in s['basis'].values():
            for row in self.store.resolve(basis).get('conditionResults',[]):results[row['result']['conditionId']]=row['result']
        results.update({r['conditionId']:r for r in e.get('conditionResults',[])})
        for c in s['conditions']:
            future=c['due'] in GATES and s['stage'] in GATES and GATES.index(c['due'])>GATES.index(s['stage'])
            if c['assessor'] not in ('reviewer',writer,e['writer']['participantId']) or future or c['applicability']['state']=='not-applicable':continue
            r=results.get(c['conditionId'],{})
            need(r.get('result')=='PASS' and r.get('conditionDigest')==c['conditionDigest'],
                 '/conditionResults/'+c['conditionId'],'Due reviewer condition is not PASS')
        return issues

    def clearance(self, subject, *, result_sources=None):
        s=self.store.resolve(subject);issues=[]
        if s.get('action')=='withdraw':
            return dict(readContract=READ_CONTRACT,clearance=False,issues=[dict(path='/subjectRef',message='Proposal withdrawn')],evaluationRefs=[],conditionResults=[],operatorChecks=[],pendingFuture=[])
        if s.get('legacyRequiresResubmission'):issues.append(dict(path='/subjectRef',message='Preserved legacy submission: create a common submission and explicitly reassess/reuse its judgment'))
        issues+=self.subject_binding_issues(subject)
        if s['stage']=='plan' and agreement.fixed(self).get('subjectRef')!=subject:
            issues.extend(agreement.issues(self, subject, s))
        try:
            from .project_work_domain import prepare
            prepare(self,s['stage'],s,self.d.document)
        except (ds.DraftError,ValueError) as exc:
            from .project_work_store import IntegrityError, RecordUnavailable
            if isinstance(exc,(IntegrityError,RecordUnavailable)):raise
            issues.extend(getattr(exc,'reference_issues',None) or [dict(path='/documents',message='Domain content or assessment basis invalid; refresh the current Matrix and assessment')])
        required=['independent-review']
        if s['stage']=='plan':required.append('a-check')
        if s['stage']=='completion':required.append('b-check')
        review_ref=self.latest(subject)
        review=self.store.resolve(review_ref) if review_ref else {}
        impact=(change_impact.assessment(self,subject,s,review,review_ref)
                if s['stage'] in GATES else None)
        evaluations=[]
        for kind in required:
            ref=self.latest(subject,kind)
            if not ref:issues.append(dict(path='/evaluations/'+kind,message='Required evaluation absent'));continue
            e=self.store.resolve(ref);evaluations.append(ref)
            issues+=self.evaluation_issues(subject,e,impact=impact if kind=='independent-review' else None)
            if self.registry and not self._saved_evaluator_valid(e):
                issues.append(dict(path='/evaluations/'+kind+'/writer',message='Saved evaluator qualification unverified or explicitly revoked'))
        def note_source(result, ref):
            if result_sources is not None:
                result_sources.setdefault(result['conditionId'], []).append(ref)
        results={}
        for ref in s['basis'].values():
            for row in self.store.resolve(ref).get('conditionResults',[]):results[row['result']['conditionId']]=(row['result'],row['performer'])
        work_results={}
        for ref in sorted(self.condition_work(s['stage']),key=lambda r:self.store.resolve(r).get('updatedAt','')):
            w=self.store.resolve(ref)
            if w['state'] not in ('reported','confirmed'):continue
            ids={c['conditionId'] for c in w.get('conditions',[])}
            for name,provenance in (('reportedResults','answerProvenance'),('confirmedResults','confirmationProvenance')):
                for r in w.get(name,[]):
                    if r['conditionId'] in ids:
                        work_results[r['conditionId']]=(r,w[provenance])
                        note_source(r, ref)
        results.update(work_results)
        for r in review.get('conditionResults',[]):
            results[r['conditionId']]=(r,review.get('writer',{}))
            note_source(r, review_ref)
        for kind in ('a-check','b-check'):
            ref=self.latest(subject,kind)
            if ref:
                e=self.store.resolve(ref)
                for r in e.get('conditionResults',[]):
                    results.setdefault(r['conditionId'],(r,e['writer']))
                    note_source(r, ref)
        operator_results={r['conditionId']:r for r in self.operator_results}
        for c in s['conditions']:
            if c['assessor']=='operator' and c['conditionId'] in operator_results:results[c['conditionId']]=(operator_results[c['conditionId']],dict(role='operator'))
        future=[];operator_checks=[]
        for c in s['conditions']:
            state=c['applicability']['state'];due=c['due']
            if state=='not-applicable' and c['applicability'].get('reason'):continue
            if due in GATES and s['stage'] in GATES and GATES.index(due)>GATES.index(s['stage']):future.append(c['conditionId']);continue
            r,performer=results.get(c['conditionId'],(None,None))
            role=performer.get('role') if isinstance(performer,dict) else performer
            person=actor_key(performer) if isinstance(performer,dict) and 'participantId' in performer else None
            if c['assessor']=='operator' or c.get('evidenceMode')=='operator-use':
                operator_checks.append(dict(conditionId=c['conditionId'],conditionDigest=c['conditionDigest'],requirement=self.document_content(c['requirement'])))
            if state!='applies' or due=='unknown' or (due not in GATES and due!=s['stage']) or not r or r['conditionDigest']!=c['conditionDigest'] or r['result']!='PASS':
                issues.append(dict(path='/conditions/'+c['conditionId'],message=DUE_RESULT_MISSING));continue
            if c['assessor'] not in (role,person,performer.get('participantId') if isinstance(performer,dict) else None):
                issues.append(dict(path='/conditions/'+c['conditionId'],message='Required assessor result not established'))
            try:
                if self._saved_condition(s,c,(r,performer)):continue
            except ds.DraftError as exc:
                from .project_work_store import IntegrityError, RecordUnavailable
                if isinstance(exc,(IntegrityError,RecordUnavailable)):raise
                issues.append(dict(path='/conditions/'+c['conditionId'],message='Saved condition evidence unavailable or unverified'))
                continue
            dependencies=[]
            if 'ref' in r.get('reason',{}):issues.extend(self.reference_issues(r['reason']['ref'],'/conditions/'+c['conditionId'].replace('~','~0').replace('/','~1')+'/reason/ref'))
            for i,ref in enumerate(r.get('evidenceRefs',[])):
                dep=self.dependency(ref);dependencies.append(dep)
                issues.extend(dict(x,path='/conditions/'+c['conditionId'].replace('~','~0').replace('/','~1')+'/evidenceRefs/'+str(i)+x['path']) for x in dep['issues'])
            operator_result=operator_results.get(c['conditionId'],{})
            if c.get('evidenceMode')=='operator-use' and (role=='operator' or (operator_result.get('result')=='PASS' and operator_result.get('conditionDigest')==c['conditionDigest'])):continue
            if c.get('evidenceMode')=='observed-result':
                if not any(x.get('sourceClass')=='host-observation' and x['observationKind'] in ('target-file','target-scan') and
                           x['liveChecked'] and x['available'] for dep in dependencies for x in dep['resolvedChecks']):
                    issues.append(self.reference_issue(subject,'/conditions/'+c['conditionId'].replace('~','~0').replace('/','~1'),'OBSERVATION_REQUIRED','live'))
            elif c.get('evidenceMode')=='operator-use':
                if not any(x.get('sourceClass')=='operator-result' and x['available'] for x in dependencies):
                    issues.append(dict(path='/conditions/'+c['conditionId'],message='Required observation or real Operator use absent'))
        result=dict(readContract=READ_CONTRACT,clearance=not issues,issues=issues,evaluationRefs=evaluations,pendingFuture=future,operatorChecks=operator_checks,
            conditionResults=[dict(result=r,performer=performer) for r,performer in results.values()])
        if impact is not None:result['changeImpact']=impact
        return result

    def _work_heads_at_approval(self, stage, decision_ref, refs):
        """Keep current Work refs only if they were heads when this approval was made."""
        candidates = {ref['id']: ref for ref in refs}
        manifest = self.m
        while candidates and manifest['previousRef']:
            previous_ref = manifest['previousRef']
            digest = previous_ref['digest']
            try:
                previous = self.store.read('manifests', digest + '.json', digest)
            except ds.DraftError:
                return {}
            if (previous['projectId'] != self.store.project or previous['documentId'] != manifest['documentId']
                    or previous['revision'] != manifest['revision'] - 1):
                return {}
            # Work revisions advance in the published history. Once a current
            # head has not been reached, older manifests cannot establish it.
            candidates = {work_id: ref for work_id, ref in candidates.items()
                          if previous['workHeads'].get(work_id) == ref}
            if previous['decisionRefs'].get(stage) != decision_ref:
                return candidates
            manifest = previous
        return {}

    def read_clearance(self, subject, current_decision):
        """Read back confirmed Operator use for the exact current approval."""
        sources = {} if current_decision else None
        value = self.clearance(subject, result_sources=sources)
        if not current_decision or not value['operatorChecks']:
            return value
        missing = {issue['path'] for issue in value['issues'] if issue.get('message') == DUE_RESULT_MISSING}
        if not missing:
            return value
        try:
            decision = self._saved_decision(current_decision)
        except RecordUnavailable:
            return value
        if decision['subjectRef'] != subject:
            return value
        approval_work = None
        conditions = {c['conditionId']: c for c in decision['conditions']
                      if c['assessor'] == 'operator' and c.get('evidenceMode') == 'operator-use'
                      and c['applicability']['state'] == 'applies'}
        rows = {row['result']['conditionId']: row for row in decision['conditionResults']
                if row['performer'] == {'role': 'operator'}}
        confirmed = {}
        for result, evidence_ref in zip(decision.get('operatorResults', []), decision.get('operatorResultRefs', [])):
            condition_id = result['conditionId']
            condition = conditions.get(condition_id)
            if ('/conditions/' + condition_id not in missing or not condition
                    or result['result'] != 'PASS' or result['conditionDigest'] != condition['conditionDigest']):
                continue
            row = rows.get(condition_id)
            if not row or row['result'] != dict(result, evidenceRefs=[*result.get('evidenceRefs', []), evidence_ref]):
                continue
            # The diagnostic also covers FAIL, NOT_RUN and mismatched results.
            # Preserve them unless every contributing record belongs to the pre-approval basis.
            refs = sources.get(condition_id, [])
            if any(ref['kind'] == 'evaluation' and ref not in decision['evaluationRefs'] for ref in refs):
                continue
            work_refs = [ref for ref in refs if ref['kind'] == 'work']
            if work_refs:
                if approval_work is None:
                    candidates = [ref for cid, condition_refs in sources.items() if '/conditions/' + cid in missing
                                  for ref in condition_refs if ref['kind'] == 'work']
                    approval_work = self._work_heads_at_approval(decision['stage'], current_decision, candidates)
                if any(approval_work.get(ref['id']) != ref for ref in work_refs):
                    continue
            try:
                evidence = self.store.resolve(evidence_ref)
            except RecordUnavailable:
                continue
            if (evidence_ref['kind'] == 'material' and evidence.get('sourceClass') == 'operator-result'
                    and evidence.get('provenance', {}).get('role') == 'operator' and evidence.get('content') == result):
                confirmed[condition_id] = row
        if confirmed:
            paths = {'/conditions/' + condition_id for condition_id in confirmed}
            value['issues'] = [issue for issue in value['issues']
                               if issue.get('message') != DUE_RESULT_MISSING or issue['path'] not in paths]
            value['operatorChecks'] = [row for row in value['operatorChecks'] if row['conditionId'] not in confirmed]
            value['conditionResults'] = [row for row in value['conditionResults']
                                         if row['result']['conditionId'] not in confirmed] + list(confirmed.values())
            value['conditionResultsSource'] = 'live-clearance-with-approved-operator-results'
            value['clearanceMeaning'] = 'Clearance checks a new decision. The saved Operator result belongs to the existing approval.'
        return value

    def decision_status(self,ref):
        s=self.store.resolve(ref);decision=self.m['decisionRefs'].get(s['stage'])
        body=self.store.resolve(decision) if decision else {}
        current=False
        if decision:
            if s['stage'] in GATES or s['stage']=='outcome':current=self.basis_current(decision)
            else:
                domain=self.m['domainRefs'].get('matrix' if s['stage']=='matrix-revision' else 'assessment')
                current=bool(domain and self.store.resolve(domain).get('decisionRef')==decision)
                for name,basis in body.get('basis',{}).items():
                    if name=='assessment' or (s['stage']=='matrix-revision' and name=='matrix'):continue
                    expected=self.m['domainRefs'].get(name) if name=='matrix' else self.m['decisionRefs'].get(name)
                    current=current and basis==expected and (basis['kind']!='decision' or self.basis_current(basis))
        return dict(decisionRef=decision,approvalRecorded=body.get('subjectRef')==ref,approvedCurrent=body.get('subjectRef')==ref and current,
            decisionMeaning='Saved Operator judgment; evaluator registration is not re-admitted for historical decisions')

    def approval_history(self, subject, *, detail=False):
        from .project_work_post_approval import History
        history = getattr(self, '_history', None)
        if history is None or history.revision != self.m['revision']:
            self._history = history = History(self)
        return history.view(subject, detail)

    def read(self,op,args):
        if op=='operation_read':return self.store.operation(args['operationId'])
        if op=='history_diff':
            import json
            a=self.store.resolve(args['before']);b=self.store.resolve(args['after'])
            return dict(before=args['before'],after=args['after'],diff=''.join(difflib.unified_diff(
                json.dumps(a,ensure_ascii=False,indent=2).splitlines(True),json.dumps(b,ensure_ascii=False,indent=2).splitlines(True))),semanticInterpretation='reviewer')
        if op=='history_read' and any(k in args for k in ('id','stage','filter')):
            check(not args.get('ref'),'/ref','direct read without list filters')
        if args.get('ref'):
            ref=args['ref'];body=self.store.resolve(ref)
            result=dict(ref=ref,body=body,readContract=READ_CONTRACT,dependency=self.dependency(ref,purpose='record'))
            if ref['kind']=='subject':result['ruleSet']=rule_set()
            if ref['kind']=='subject':
                evaluation=self.latest(ref)
                review=self.condition_review(ref,self.store.resolve(evaluation) if evaluation else None,evaluation)
                binding=self.subject_binding_issues(ref)
                if review['required'] and binding:review.update(satisfied=False,issues=review['issues']+binding)
                result.update(self.approval_history(ref, detail=True))
                status = self.decision_status(ref)
                current_decision = status['decisionRef'] if status['approvedCurrent'] else None
                result.update(self.read_clearance(ref, current_decision), **status,
                              requiredPriorEvaluationRef=self.required_prior(ref), conditionDefinitionReview=review)
                if body['stage']=='plan' and ref==self.m['subjectHeads'].get('plan') and not result['approvalRecorded']:
                    result['planAgreement']=agreement.current_binding(self, ref, body)
            if ref['kind']=='evaluation' and 'planAgreement' not in body:result.update(requiredPriorEvaluationRef=self.required_prior(body['subjectRef']),eligibility=self.evaluation_eligibility(ref))
            if ref['kind']=='subject' and body.get('stage') in (*GATES,'feedback'):
                from .project_work_views import completion_retention
                retained=completion_retention(self)
                saved=retained['stageDecisions'].get(body['stage'],{})
                feedback_match=(body['stage']=='feedback' and result['approvalRecorded'] and
                    result['decisionRef']==retained.get('feedbackDecisionRef'))
                if ref==saved.get('subjectRef') or feedback_match:result['retainedCompletion']=retained
            if self.context is not None and op in ('history_read','submission_read'):
                result['observationCapture']=dict(operation='material_save',payload=dict(content=dict(ref=ref)),
                    meaning='Authenticated content read; no execution asserted. Optional explicit capture; this read does not write.')
            return result
        if op=='history_read':
            from .project_work_views import history
            return history(self,args)
        heads=self.m['workHeads' if op=='work_read' else 'messageHeads' if op=='message_read' else 'subjectHeads' if op=='submission_read' else 'evaluationHeads' if op=='evaluation_read' else 'materialRefs']
        refs=list(heads.values()) if op!='history_read' else []
        history_count=self.store.record_count() if op=='history_read' else None
        from .project_work_store import RecordUnavailable, unavailable
        from .project_work_views import review_state
        if op=='work_read':
            role=self.context.role if self.context else 'operator'
            def priority(ref):
                try:work=self.store.resolve(ref)
                except RecordUnavailable as exc:
                    unavailable(exc)  # Primary records and integrity failures stay strict.
                    return (0,False,False,'',ref['id'])
                return (1,work.get('state') not in ('confirmed','withdrawn'),(work.get('assignee') in (self.actor,role) or self._work_successor(work,'assignee')),work.get('updatedAt',''),ref['id'])
            refs.sort(key=priority,reverse=True)
        if args.get('id'):refs=[r for r in refs if r['id']==args['id']]
        if args.get('stage') and op=='submission_read':refs=[heads[args['stage']]] if args['stage'] in heads else []
        digest=(self.d.document.get('commonStateRef') or {}).get('digest')
        cursor=args.get('cursor',dict(offset=0,manifestDigest=digest))
        check(cursor['manifestDigest']==digest,'/cursor','unchanged listing snapshot','STALE')
        offset=cursor['offset'];items=[];total=0
        if op=='history_read':
            selected=(row['ref'] for row in self.store.records(offset,args.get('limit',20)))
        else:selected=refs[offset:offset+args.get('limit',20)]
        for r in selected:
            row=dict(ref=r,**(dict(currentness='not-checked') if r['kind'] in ('subject','evaluation') else {}))
            try:body=self.store.resolve(r)
            except RecordUnavailable as exc:row.update(unavailable(exc))
            else:
                if r['kind']=='subject':row['evaluationRef']=self.latest(r)
                if len(ds.encode(body))<=16384:row['body']=body
                else:row.update(bodyAvailableByRef=True,title=body.get('title','')[:512],state=body.get('state'),stage=body.get('stage'),action=body.get('action'))
                try:
                    if r['kind']=='subject':row.update(self.decision_status(r))
                    row.update(review_state(self,r,body))
                except RecordUnavailable as exc:row.update(availability='unavailable',issues=[unavailable(exc)])
            size=len(ds.encode(row))
            if items and total+size>192*1024:break
            items.append(row);total+=size
        end=offset+len(items)
        count=history_count if history_count is not None else len(refs)
        result=dict(items=items,nextCursor=dict(offset=end,manifestDigest=digest) if end<count else None,total=count)
        if op=='work_read':result.update(reviewContractVersion=REVIEW_CONTRACT_VERSION,subjectHeads=self.m['subjectHeads'],domainRefs=self.m['domainRefs'],decisionRefs=self.m['decisionRefs'],
            migration=self.m['migration'] and dict(unclassified=self.m['migration']['unclassified']),
            nextAction='Read the assigned work and current subject; submit documents or record a judgment through the common schema.')
        if op=='work_read':
            from .project_work_views import completion_retention, strategy_plan_work_next_action
            result['retainedCompletion']=completion_retention(self)
            if result['retainedCompletion']['nextAction']=='strategy':
                result['nextAction']='保存済み周回は完了しています。現在MatrixのGap分析・次Outcome判断へ進んでください。新しい判断には現在の基礎を使います。'
            elif result['retainedCompletion']['nextAction'] == 'current-work' and not {'id', 'stage', 'cursor'}.intersection(args):
                result['nextAction'] = strategy_plan_work_next_action(self, result['nextAction'])
        return result

    def mutate(self,op,args,cancelled=None,request_digest=None):
        check(self.context is not None and schema.allowed(self.context.role,op),'/operation','authenticated permitted participant','ROLE_DENIED')
        p=args['payload'];input_digest=request_digest or ds.digest(dict(operation=op,arguments=args))
        existing=self.store.operation(args['operationId'])
        if existing['receipt']:
            receipt=existing['receipt'];check(receipt['inputDigest']==input_digest and receipt['writer']==self.writer,
                '/operationId','same operation input and authenticated writer','OPERATION_CONFLICT')
            if existing['state']=='committed':return receipt['result']
        check(args['expected']['manifestRef']==self.d.document.get('commonStateRef'),'/expected/manifestRef','current manifest','STALE')
        with transaction(self,args['operationId'],existing['receipt']):
            return self._mutate(op,args,input_digest,cancelled)

    def _mutate(self,op,args,input_digest,cancelled):
        p=args['payload']
        if op=='work_save':result=dict(workRefs=self.work(p))
        elif op=='material_save':
            result=dict(materialRef=self.material(p))
            if 'content' in p and 'ref' in p['content']:
                result['capture']=dict(source=p['content'],content=self.document_content(p['content']),meaning='Content delivered in this response, not execution evidence')
        elif op=='submission_save':
            previous = self.m['subjectHeads'].get('plan')
            bind_existing = p.get('action') == 'bind-plan-agreement'
            bind_requested = 'planAgreementRef' in p
            check(bind_requested == ('reflection' in p), '/payload/planAgreementRef', 'agreement and reflection together')
            if bind_existing:
                check(p['subjectRef'] == previous, '/payload/subjectRef', 'current Plan proposal', 'STALE')
                subject = previous
            else:
                check(not bind_requested or p.get('stage')=='plan', '/payload/planAgreementRef', 'Plan submission only')
                if bind_requested:
                    check(previous is not None, '/payload/planAgreementRef', 'current Plan proposal required', 'BASIS_REQUIRED')
                    agreement.require_unfixed(self, previous)
                subject = self.submit(p)
            result = dict(subjectRef=subject)
            if bind_requested:
                result['planAgreementBindingRef'] = agreement.bind(self, p, previous, subject)
        elif op=='evaluation_save':result=self.evaluate(p)
        elif op=='message_send':
            self.content(p['content'])
            for r in p.get('relatedRefs',[]):self.store.resolve(r)
            if p.get('replyTo'):self.store.resolve(p['replyTo'])
            body=dict(p,id=uid(),revision=1,writer=self.writer,createdAt=now())
            ref=self.store.record('message',body);self.m['messageHeads'][ref['id']]=ref;result=dict(messageRef=ref)
            if self.m['migration']:
                pending=[x for x in self.m['migration']['unclassified'] if x['ref'] in p.get('relatedRefs',[])]
                for row in pending:self.m['migration']['mappings'][row['sourceKey']]=ref
                self.m['migration']['unclassified']=[x for x in self.m['migration']['unclassified'] if x not in pending]
        else:raise ds.DraftError('UNKNOWN_OPERATION')
        return self.store.commit(args['operationId'],self.writer,input_digest,result,
            before_publish=lambda:ds.need(cancelled is None or not cancelled.is_set(),'CANCELLED'))


def operate(d, session_expected, op, args, context, registry, session, cancelled=None,request_digest=None):
    owner=Owner(d,context,registry,session)
    if op in schema.WRITES:value=owner.mutate(op,args,cancelled,request_digest)
    else:value=owner.read(op,args)
    if 'readPage' in args or len(ds.encode(value))>256*1024:
        from .project_plan_read import page
        material_ref=value.get('materialRef')
        value=page(value,args.get('readPage') or dict(offset=0))
        if material_ref:value['materialRef']=material_ref
    result=dict(value=value,expected=owner.expected(session.expected(session.load()[0],d)),contractVersion=1,readContract=READ_CONTRACT,
                operationId=args.get('operationId'),
                schemas={})
    if op in ('work_read','submission_read'):
        from .project_mcp import operations_for
        catalog=operations_for(False,role=context.role)
        del result['schemas']
        result['schemaRequests']=[dict(tool='kmad_draft_list',arguments=dict(schemaFor=name))
            for name in (('kmad_work_save','kmad_submission_save') if op=='work_read' else ('kmad_evaluation_save',)) if name in catalog]
    return result
