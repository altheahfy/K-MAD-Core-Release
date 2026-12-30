"""Bounded, process-local diagnostics. No business decisions, credentials or I/O."""
from collections import deque
import json
import threading
import time

EVENT_BYTES = 2048
RING_BYTES = 524288
RING_EVENTS = 256
RETENTION_SECONDS = 900
OPERATION_EVENTS = 8
MAX_COUNT = 2**53 - 1


class Ring:
    """Best effort, nonblocking sink. Storage contains only encoded safe fields."""
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.lock = threading.Lock()
        self.events = deque()
        self.bytes = 0
        self.enabled = True
        self.stats = dict(dropped=0, truncated=0, expired=0, failure=0)

    def count(self, key):
        self.stats[key] = min(MAX_COUNT, self.stats[key] + 1)

    def encode(self,event):
        return json.dumps(event,ensure_ascii=True,separators=(',',':')).encode('ascii')

    def expire(self, now):
        while self.events and now - self.events[0][0] >= RETENTION_SECONDS:
            _, raw = self.events.popleft()
            self.bytes -= len(raw)
            self.count('expired')

    def append(self, event):
        if not self.enabled:
            return
        try:
            # Fields are supplied by our owner boundary, never by arbitrary payloads.
            safe = {}
            for key in ('traceId', 'operation', 'entry', 'phase', 'effect'):
                value = event.get(key)
                if type(value) is str and len(value) <= 128:
                    safe[key] = value
            raw = self.encode(safe)
            if len(raw) > EVENT_BYTES:
                self.count('truncated')
                return
            if not self.lock.acquire(False):
                self.count('dropped')
                return
            try:
                now = self.clock()
                self.expire(now)
                while len(self.events) >= RING_EVENTS or self.bytes + len(raw) > RING_BYTES:
                    _, old = self.events.popleft()
                    self.bytes -= len(old)
                    self.count('dropped')
                self.events.append((now, raw))
                self.bytes += len(raw)
            finally:
                self.lock.release()
        except Exception:
            self.count('failure')

    def snapshot(self):
        """Internal test/debug observation only; never a public Core operation."""
        if not self.lock.acquire(False):
            return None
        try:
            self.expire(self.clock())
            return dict(events=[json.loads(raw) for _, raw in self.events], bytes=self.bytes,
                        stats=dict(self.stats))
        finally:
            self.lock.release()


sink = Ring()


def emit(scope, phase, *, terminal=False):
    try:
        with scope.lock:
            limit = OPERATION_EVENTS if terminal else OPERATION_EVENTS - 1
            if scope.events >= limit:
                sink.count('dropped')
                return
            scope.events += 1
            event = dict(traceId=scope.trace_id, operation=scope['operation'], entry=scope.entry,
                         phase=phase, effect=scope['state'] if scope.write else 'read')
        sink.append(event)
    except Exception:
        # Even an unavailable/failed formatter or sink does not change the operation.
        pass


def finalize(value, operation):
    """Attach owner facts; never derive successful commit from a return value."""
    from . import draft_store as ds
    from .project_plan_validation import owner_details, public_details
    scope = ds._effect.get()
    if scope is not None and scope['operation']=='unknown':operation='unknown'
    if scope is None or scope['operation'] != operation:
        return value
    # Static document schemas are deliberately closed and are not business
    # envelopes. Their internal scope must not change the public document.
    if operation in ('orientation', 'guide', 'connection_guide'):
        return value
    # Retained results/replays belong to the original operation, not this
    # delivery's new scope. Never rewrite their correlation identity.
    value.setdefault('diagnosticContext', dict(traceId=scope.trace_id, operation=operation))
    if scope.write:
        observed = value.get('effect')
        snapshot = scope.snapshot()
        # A timeout/pending envelope may be uncertain while the live owner has
        # not yet started publication. Do not turn that delivery into no-effect.
        if (snapshot['state'] != 'committed' and type(observed) is dict and
                observed.get('operation') == operation and observed.get('state') in ('unknown', 'committed')):
            snapshot = dict(observed)
        value['effect'] = snapshot
    if value.get('ok') is False:
        error = value.setdefault('error', {})
        details = public_details(error.get('details')) or owner_details(error.get('code'), actor=scope.role)
        if details is None:
            details = dict(phase='internal', issues=[dict(path='/', condition='cause-undetermined',
                expected='Cause not determined; report this operation and trace without repeating a write.',
                nextActor=scope.role or 'author', recovery=dict(kind='report-limit', operation='list', guide='recovery/unknown'))],
                primaryIssueIndex=0, totalCount=1, truncated=False, validationScope='first-failure')
        for row in details['issues']:
            row.setdefault('nextActor', scope.role or 'author')
            row.setdefault('recovery', dict(kind='correct-input', operation=operation, guide='recovery/invalid-input'))
            recovery = row['recovery']
            if recovery['operation'] == 'read':
                stage = operation.split('_')[0]
                recovery['operation'] = stage + '_read' if stage in ('plan', 'design', 'implementation', 'completion') else 'list'
        if scope.write and value['effect']['state'] == 'not-executed':
            details['saved'] = False
        else:
            details.pop('saved', None)
        error['details'] = details
    return value


STAGES = ('executionData','designData','implementationData','completionData')
DETAIL_FIELDS = ('problemDetails','approvedProblemDetails','fixedIssueDetails')
CONTEXT_FIELDS = ('problemContext','approvedProblemContext','fixedIssueContext')


def reference_issue(value):
    """Closed, bounded public projection of common-work reference diagnostics."""
    from . import draft_store as ds
    from .project_protocol import validate_shape
    from .project_work_schema import REF
    from .project_plan_validation import safe_target_relative_path
    if type(value) is not dict or value.get('checkPurpose') not in ('record','live'):return None
    code=value.get('code');path=value.get('path');message=value.get('message')
    if not (type(code) is str and 0<len(code)<=80 and all(c.isupper() or c.isdigit() or c=='_' for c in code)):return None
    if not (type(path) is str and (path=='' or path.startswith('/')) and len(path)<=2048):return None
    if not (type(message) is str and len(message)<=512):return None
    try:validate_shape(value.get('ref'),REF)
    except ds.DraftError:return None
    if len(ds.encode(value['ref']))>512:return None
    row={k:value[k] for k in ('code','path','ref','checkPurpose','message')}
    recovery=value.get('recovery',{})
    if (type(recovery) is dict and recovery.get('operation') in ('history_read','material_save','evaluation_save') and
        recovery.get('nextActor') in ('reviewer','author','strategy','operator') and
        recovery.get('guide') in ('reference/selected-read','recovery/stale','recovery/findings')):
        row['recovery']={k:recovery[k] for k in ('operation','nextActor','guide')}
    else:return None
    relative=safe_target_relative_path(value.get('targetRelativePath'))
    if relative is not None:row['targetRelativePath']=relative
    return row


def metadata(value):
    """Only typed diagnostic metadata, never arbitrary *Details or source prose."""
    from .project_plan_validation import public_details
    result = {}
    if type(value) is not dict:return result
    if value.get('readContract')==2:
        result['readContract']=2
        for key in ('clearance','usableForClearance','available','liveChecked','complete'):
            if type(value.get(key)) is bool:result[key]=value[key]
        for key,allowed in (
                ('checkPurpose',('record','live')),('dependencyState',('same','changed','unverified','unavailable')),
                ('observationKind',('record-read','target-file','target-scan','agent-statement','operator-result','record-only')),
                ('sourceAvailability',('available','unknown','unavailable'))):
            if value.get(key) in allowed:result[key]=value[key]
        rows=value.get('issues',[])
        if type(rows) is list and rows:
            safe=[reference_issue(x) for x in rows]
            result['issues']=[x for x in safe[:20] if x is not None]
            result.update(issuesTotalCount=len(rows),issuesTruncated=len(result['issues'])!=len(rows),issuesReadWith='history_read')
    context = value.get('diagnosticContext')
    if type(context) is dict and set(context)=={'traceId','operation'}:
        from . import draft_store as ds
        try:
            ds.uid(context['traceId'])
            if type(context['operation']) is str and len(context['operation'])<=80:
                result['diagnosticContext']=dict(context)
        except ds.DraftError:
            pass
    for key in DETAIL_FIELDS:
        safe=public_details(value.get(key))
        if safe:result[key]=safe
    for key in CONTEXT_FIELDS:
        context=value.get(key)
        if type(context) is dict and context.get('pathBase') in ('arguments','evaluation-response','request','state'):
            code=context.get('code')
            if type(code) is str and len(code)<=80 and all(c.isupper() or c.isdigit() or c=='_' for c in code):
                result[key]=dict(code=code,pathBase=context['pathBase'])
                subject=context.get('subject',{})
                if type(subject) is dict:
                    safe={}
                    digest=subject.get('requestDigest')
                    if type(digest) is str and len(digest)==64 and all(c in '0123456789abcdef' for c in digest):safe['requestDigest']=digest
                    ref=subject.get('evaluationRef')
                    if type(ref) is dict:
                        from .project_protocol import RECORD_REF,validate_shape
                        try:
                            validate_shape(ref,RECORD_REF)
                            if len(json.dumps(ref))<=512:safe['evaluationRef']=dict(ref)
                        except Exception:pass
                    if safe:result[key]['subject']=safe
    if any(key in result for key in DETAIL_FIELDS):
        for key in ('clearance','ready','approvedCurrent','completedCurrent'):
            if type(value.get(key)) is bool:result[key]=value[key]
        for key in ('problem','approvedProblem','fixedIssue'):
            if type(value.get(key)) is str and len(value[key])<=80:result[key]=value[key]
    return result


def preserve(source, target):
    """Carry safe owner diagnostics through receipt/page/transport projections."""
    from .project_plan_validation import public_details
    target.update(metadata(source))
    # Preserve the first exact common-reference denial in a small envelope.
    # Full issues remain available through paging; this is never a clearance.
    def first_reference(item,depth=0):
        if depth>16 or type(item) is not dict:return None
        if item.get('readContract')==2:
            rows=item.get('issues',[])
            if type(rows) is list:
                for row in rows:
                    safe=reference_issue(row)
                    if safe:return dict(readContract=2,issues=[safe],issuesTotalCount=len(rows),
                        issuesTruncated=True,readWith='history_read',clearance=False)
        for key in ('workData','value','record','eligibility','conditionDefinitionReview','stages','evaluationStates',
                    'plan','design','implementation','completion','independent-review','a-check','b-check','dependency','referenceDiagnostics'):
            found=first_reference(item.get(key),depth+1)
            if found:return found
        return None
    common=first_reference(source)
    if common:target.setdefault('workData',{})['referenceDiagnostics']=common
    safe=public_details(source.get('error',{}).get('details'))
    if safe and 'error' in target:target['error']['details']=safe
    for stage in STAGES:
        body=source.get(stage)
        if type(body) is dict:
            values=metadata(body)
            if values:
                dest=target.setdefault(stage,{})
                dest.update(values)
                for key in ('clearance','ready','approvedCurrent','completedCurrent'):
                    if type(body.get(key)) is bool:dest[key]=body[key]
                for key in ('problem','approvedProblem','fixedIssue'):
                    if key in body and type(body[key]) is str and len(body[key])<=80:dest[key]=body[key]
                if type(body.get('issues')) is list:
                    dest['issues']=[x for x in body['issues'][:1] if type(x) is str and len(x)<=80]
    return target


def compact(value, operation=None):
    """An <=8 KiB last-resort envelope retaining the primary owner denial."""
    from .project_remote import failure
    effect=value.get('effect',{})
    state=effect.get('state') if effect.get('operation')==operation else None
    if state not in ('not-executed','committed','unknown'):state=None
    original_code=value.get('error',{}).get('code')
    normal_negative=any(type(value.get(stage)) is dict and any(value[stage].get(k) for k in DETAIL_FIELDS) for stage in STAGES)
    result=(dict(ok=True,mode=value.get('mode','blocked'),expected=None) if value.get('ok') and normal_negative else
            failure(original_code or ('COMMIT_UNKNOWN' if state else 'READ_SIZE_LIMIT'), effect=state,operation=operation))
    if state:result['effect']=dict(state=state,operation=operation)
    preserve(value,result)
    if 'referenceDiagnostics' in result.get('workData',{}):
        # The bounded denial above replaces the potentially large full issue list.
        for key in ('issues','issuesTotalCount','issuesTruncated','issuesReadWith'):result.pop(key,None)
    if 'error' in result and 'details' not in result['error']:
        from .project_plan_validation import owner_details
        result['error']['details']=owner_details(result['error']['code']) or dict(phase='internal',issues=[dict(path='/',condition='cause-undetermined',expected='Cause not determined; inspect the original operation before retrying.',nextActor='author',recovery=dict(kind='report-limit',operation='list',guide='recovery/unknown'))],primaryIssueIndex=0,totalCount=1,truncated=False,validationScope='first-failure')
    for container in [result.get('error',{}),*result.values()]:
        if type(container) is not dict:continue
        for key in ('details',*DETAIL_FIELDS):
            details=container.get(key)
            if type(details) is dict and details.get('issues'):
                total=details.get('totalCount',len(details['issues']))
                details['issues']=details['issues'][:1]
                details.update(primaryIssueIndex=0,totalCount=total,truncated=True)
    result['readWith'] = (operation.split('_')[0]+'_read' if operation and operation.startswith(('plan_','design_','implementation_','completion_')) else 'list')
    # At most four stages, three bounded primary details each. Keep the current
    # failure before historical diagnostics if a maliciously large view arrives.
    if len(json.dumps(result,ensure_ascii=False).encode('utf8'))>8192:
        for stage in STAGES:
            body=result.get(stage,{})
            for key in ('approvedProblemDetails','approvedProblemContext','fixedIssueDetails','fixedIssueContext'):
                body.pop(key,None)
    # Only one stage is the subject of a single operation. An oversized combined
    # read keeps that stage (or the first current denial), never a random tail.
    if len(json.dumps(result,ensure_ascii=False).encode('utf8'))>8192:
        wanted={'plan':'executionData','design':'designData','implementation':'implementationData','completion':'completionData'}.get((operation or '').split('_')[0])
        wanted=wanted if wanted in result else next((s for s in STAGES if s in result),None)
        for stage in STAGES:
            if stage!=wanted:result.pop(stage,None)
    # A receipt is already a validated bounded public control reference.
    for key in ('expected','resultRef','operationId','callId','receipt','remote'):
        item=value.get(key)
        if item is not None:
            from .project_protocol import OUTPUT,validate_shape
            from .project_protocol import RECORD_REF
            schema=RECORD_REF if key=='resultRef' else OUTPUT['properties'].get(key)
            try:
                if schema is not None:
                    validate_shape(item,schema)
                    candidate=dict(result,**{key:item})
                    if len(json.dumps(candidate,ensure_ascii=False).encode('utf8'))<=8192:result=candidate
            except Exception:pass
    return result
