"""Per-call common transport authorization and disposable status projection."""
import copy
import uuid
from contextlib import ExitStack, nullcontext

AUTHORIZATION_CONTRACT = "per-call-role-code-v1"
BRIDGE_ID = str(uuid.uuid4())
from . import draft_store as ds
from .project_participants import Registry, ROLES
from .project_session import ProjectSession
from .project_document import locked, publish, safe_path
from .project_revision import now

AUTH_SCHEMA = dict(type='object', additionalProperties=False,
    required=['roleCode', 'expectedRole', 'contextRef'], properties=dict(
        roleCode=dict(type='string', minLength=45, maxLength=45,description='Secret from your connection instructions.'),
        expectedRole=dict(enum=list(ROLES),description='Your assigned role.'), contextRef=dict(type='string', format='uuid',description='Copy connection context unchanged.')))


class LocalRouteChecks:
    """Last successful check for each participant of one installed stdio worker."""

    def __init__(self):
        self.checked = {}

    @staticmethod
    def route(state):
        return tuple(state[k] for k in (
            'sessionId', 'ownerPid', 'ownerStartTime', 'routingEpoch', 'documentPath', 'documentId', 'projectId'))

    def previous(self, connection):
        check = self.checked.get((connection.installation, connection.participant))
        if check is not None and check['authorization'] == connection.provenance():
            return check
        return None

    def require(self, connection, state):
        check = self.previous(connection)
        if not check or check['route'] != self.route(state):
            from .project_plan_validation import PlanInputError
            error = PlanInputError('ROUTE_STALE', [dict(path='/', condition='connection-check-required',
                expected='Run kmad_connection_check for this participant, then obtain a fresh kmad_draft_list.',
                nextActor=connection.role,
                recovery=dict(kind='read-current', operation='connection_check', guide='recovery/stale'))],
                phase='precondition')
            error.message = 'Run kmad_connection_check to verify the current Project and role before this operation.'
            raise error

    def comparison(self, connection, project):
        check = self.previous(connection)
        if check is None or project is None:
            return dict(state='unknown')
        previous = check['project']
        if all(previous[k] == project[k] for k in ('documentId', 'projectId')):
            return dict(state='same-project')
        return dict(state='changed-project', previous=previous)

    def confirm(self, connection, state, project):
        self.checked[(connection.installation, connection.participant)] = dict(
            authorization=connection.provenance(), route=self.route(state),
            project={k: project[k] for k in ('documentId', 'projectId', 'name')})


def input_schema(schema):
    result = copy.deepcopy(schema)
    result['properties']['auth'] = AUTH_SCHEMA
    result['required'] = [*result['required'], 'auth']
    if 'oneOf' in result:result['oneOf']=[input_schema(v) if 'properties' in v else v for v in result['oneOf']]
    return result


def share_auth(schema):
    """Display-only sharing of the existing per-call credential shape."""
    result=copy.deepcopy(schema);found=[]
    def visit(node):
        if isinstance(node,list):
            for item in node:visit(item)
        elif isinstance(node,dict):
            props=node.get('properties',{})
            if props.get('auth')==AUTH_SCHEMA:found.append(props)
            for key,value in node.items():
                if key!='auth':visit(value)
    visit(result)
    if len(found)>1:
        result.setdefault('$defs',{})['ConnectionAuth']=copy.deepcopy(AUTH_SCHEMA)
        for props in found:props['auth']={'$ref':'#/$defs/ConnectionAuth'}
    return result


def common_stage_hint(owner):
    from .assessments import AssessmentCollection
    from .project_revision import key
    from .project_work import GATES
    from .project_work_domain import matrix_state, retained_outcome_next
    from .project_work_outcome import status
    from .project_work_views import stage_views

    domains = owner.m['domainRefs']
    decisions = owner.m['decisionRefs']
    if domains.get('outcome') or decisions.get('outcome'):
        unknown = ('outcome', 'start/current-state', '採用Outcomeの現在性と理由を先に確認してください。')
        try:
            outcome = status(owner)
            if outcome['current'] and outcome['decisionRef'] == decisions.get('outcome'):
                for stage in GATES:
                    ref = decisions.get(stage)
                    if not ref or not owner.basis_current(ref):
                        return stage, None, ''
                return 'feedback', 'completion/feedback', ''
            if decisions.get('feedback') and decisions.get('completion'):
                guidance = retained_outcome_next(outcome, stage_views(owner).get('plan', {}))
                if guidance:
                    return 'outcome', 'matrix/outcome', guidance
            return unknown
        except ds.DraftError:
            return unknown

    matrix_ref = domains.get('matrix')
    if not matrix_ref:
        return 'matrix', 'matrix/formation', '開発の開始を本人が選んだら、初期Matrixを形成します。'
    unknown = ('matrix', 'start/current-state', '現在のMatrixとAssessmentの対応を先に確認してください。')
    try:
        assessment_ref = domains.get('assessment')
        if not assessment_ref or owner.store.resolve(assessment_ref)['content'].get('matrixRef') != matrix_ref:
            return unknown
        state = matrix_state(owner)
        collection = AssessmentCollection.from_dict(state['assessments'])
        applicable = {key(cell) for cell in state['source']['content']['cells'] if cell['applies'] == 'YES'}
        if collection.cells.keys() != applicable:
            return unknown
    except (ds.DraftError, ValueError, TypeError, KeyError):
        return unknown
    if not applicable:
        return 'matrix', 'matrix/assessment', 'Matrixで評価の対象となるCellの範囲を確認してください。'
    evaluated = sum(record.status in ('achieved', 'gap') for record in collection.cells.values())
    if not evaluated:
        return 'matrix', 'matrix/assessment', '現在のMatrixを評価し、Gapを確認してください。'
    purpose = '未評価のCellが残っています。Gapと根拠を確かめてからOutcomeを相談してください。' if evaluated < len(applicable) else ''
    return 'outcome', 'matrix/outcome', purpose


def stage_hint(d, mode, outcome):
    """Navigate persisted decisions, not evidence clearance or scan refresh.

    The stage reader still establishes currentness. Never let historical heads
    or decisions for a different basis advance the suggested work.
    """
    from . import project_execution as plan, project_design as design, project_implementation as impl
    if mode != 'adopted':return 'matrix',None
    if outcome is None:
        # Historical navigation only; Completion reader checks all live differences.
        from . import project_completion as completion
        c=completion.state(d);rounds=[]
        for rid in c['heads']:
            retained=completion.retained_decision(d,c,rid,None)
            if retained and retained.get('decisionRef'):rounds.append(rid)
        if len(rounds)==1:return 'completion',rounds[0]
        return 'matrix',None
    p=plan.state(d);fixed=p['fixedRef']
    if not fixed:return 'plan',None
    f=plan.load(d,fixed)
    if (f['subject']!=outcome or f['content']['request']['proposalRef']!=p['headRef'] or
            p['headRef'] in p['withdrawn']):return 'plan',None
    c=design.state(d);head=c['headRef'];approved=c['approved']
    if (not head or head in c['withdrawn'] or not approved or
            design.read(d,c,head)['content']['fixedPlanRef']!=fixed or
            design.read(d,c,approved)['content']['proposalRef']!=head):return 'design',None
    rounds=[rid for rid,ref in c['rounds'].items()
            if design.read(d,c,ref)['content']['approvedRef']==approved]
    i=impl.state(d);pending=[]
    for rid in rounds:
        claim=i['heads'].get(rid);pair=i['decisions'].get(rid)
        if (not claim or claim in i['withdrawn'] or not pair or
                impl.read(d,i,pair['approvalRef'])['content']['claimRef']!=claim):pending.append(rid)
    candidates=pending or rounds
    return ('implementation' if pending or not rounds else 'completion'),(candidates[0] if len(candidates)==1 else None)


def execute(path, operation, arguments, cancelled=None, _target=None, _prepared=False, runtime_paths=None,
            *, local_route_checks=None, entry_route=None):
    from .project_participants import WRITES
    from .project_diagnostics import finalize
    role = arguments.get('auth', {}).get('expectedRole') if type(arguments) is dict and type(arguments.get('auth')) is dict else None
    role = role if role in ('author', 'reviewer', 'strategy') else None
    with ds.operation_effect(operation, write=operation in WRITES, entry='role-bridge', role=role):
        preview = getattr(runtime_paths, 'preview', None)
        if preview:
            from .project_document import effect_guard
            from .project_preview import MCP_READS
            from .project_work_schema import READS
            if operation not in MCP_READS | READS:
                try:
                    preview.require_active()
                except ds.DraftError as exc:
                    return finalize(dict(**exc.payload(), mode='blocked', expected=None), operation)
                with effect_guard(preview.require_active):
                    return finalize(_execute_authorized(path, operation, arguments, cancelled, _target, _prepared,
                                       runtime_paths, local_route_checks, entry_route), operation)
        return finalize(_execute_authorized(path, operation, arguments, cancelled, _target, _prepared,
                           runtime_paths, local_route_checks, entry_route), operation)


def _execute_authorized(path, operation, arguments, cancelled, _target, _prepared, runtime_paths, local_route_checks, entry_route):
    registry = Registry(path)
    try:
        if local_route_checks is not None:
            ds.need(getattr(runtime_paths, 'binding', None) and runtime_paths.host_session_id and
                    getattr(runtime_paths, '_bridge_guard', None), 'SETUP_REQUIRED')
        if getattr(runtime_paths, 'binding', None):
            if local_route_checks is None:
                runtime_paths.validate(path)
            else:
                runtime_paths.validate_installation(path)
            registry.bound_installation = runtime_paths.binding['installationId']
        ds.need(type(arguments) is dict and 'auth' in arguments, 'UNAUTHENTICATED')
        auth = arguments['auth']; ds.exact(auth, ('roleCode', 'expectedRole', 'contextRef'))
        args = {k:v for k,v in arguments.items() if k != 'auth'}

        def session_for(connection):
            return ProjectSession(path, connection=connection, runtime_paths=runtime_paths,
                                  local_route_checks=local_route_checks,
                                  confirming_route=operation == 'connection_check')

        prepare_target = operation == 'list' or (operation == 'connection_check' and local_route_checks is None)
        if prepare_target and not _prepared:
            with registry.lock():
                connection=registry.authenticate_code(auth['roleCode'],auth['expectedRole'],auth['contextRef'])
                registry.verify(connection,operation)
            session=session_for(connection)
            from .project_target_binding import prepare_read
            prepared=prepare_read(session)
            return execute(path,operation,arguments,cancelled,(prepared,connection),True,runtime_paths,
                           local_route_checks=local_route_checks, entry_route=entry_route)
        if operation in ('cognition', 'plan_source_scan'):
            with registry.lock():
                connection=registry.authenticate_code(auth['roleCode'],auth['expectedRole'],auth['contextRef'])
                session=session_for(connection)
                if local_route_checks is not None:
                    registry.verify(connection,operation)
                    with locked(session.lockpath):
                        session.load()
            return session.execute(operation,args,cancelled)
        with registry.lock():
            connection = registry.authenticate_code(auth['roleCode'], auth['expectedRole'], auth['contextRef'])
            registry.verify(connection, operation)
            if _target: registry.verify(_target[1],operation)
            from .project_protocol import PLAN_WRITES, DESIGN_WRITES, IMPLEMENTATION_WRITES, COMPLETION_WRITES
            if operation.startswith('handoff_'):
                from .project_handoff import REQUEST_LIMIT
                ds.need(len(ds.encode(arguments)) <= REQUEST_LIMIT, 'SIZE_LIMIT')
            if operation in PLAN_WRITES | DESIGN_WRITES | IMPLEMENTATION_WRITES | COMPLETION_WRITES | {'plan_delta_preview'}:
                from .project_plan_validation import require, WRITE_LIMIT
                require(len(ds.encode(arguments)) <= WRITE_LIMIT, '/', 'encodedSize',
                        'bounded request including auth', 'SIZE_LIMIT', limit=WRITE_LIMIT, unit='bytes')
            session = session_for(connection)
            session.connection_id=BRIDGE_ID
            if operation != 'connection_check':
                # Auth lock stays owned through the effect; _execute owns route/doc locks.
                return session._execute(operation, args, cancelled,target_read=_target[0] if _target else None)
            ds.exact(args, ())
            with locked(session.lockpath), ExitStack() as locks:
                s, _ = session.load()
                project = None; expected = None; target_code = None;mode='none';stage=None;round_id=None
                common_owner = None
                guide_section = None
                stage_purpose = ''
                if s['documentPath'] is not None:
                    d = session.document(s)
                    document_lock = d._locked()
                    if local_route_checks is not None:
                        locks.enter_context(document_lock)
                        document_lock = nullcontext()
                    with document_lock:
                        d._load(); session.check(s, d)
                        expected = session.expected(s, d)
                        if local_route_checks is None:
                            from .project_target_binding import read_projection
                            target_code=read_projection(session,s,d,_target[0] if _target else None)
                        from . import project_execution as execution
                        from .project_adoption import inspect
                        outcome = None
                        mode=inspect(d)
                        if mode == 'adopted' and d.document.get('schemaVersion') != 4:
                            # Connection metadata must not refresh scan evidence under these locks.
                            outcome = execution.expected(d,expected,execution.state(d),connection)['outcomeRef']
                        project = dict(documentId=s['documentId'], projectId=s['projectId'], outcomeRef=outcome, name=d.document['workspace']['projects'][0]['working']['content']['name'])
                        if d.document.get('schemaVersion') == 4:
                            from .project_work import Owner
                            common_owner = Owner(d, connection)
                            stage, guide_section, stage_purpose = common_stage_hint(common_owner)
                        else:
                            stage,round_id=stage_hint(d,mode,outcome)
                reader_stage='design' if stage in ('implementation','completion') and round_id is None else stage
                stamp = now()
                result = dict(ok=True, verifiedRole=connection.role, participantId=connection.participant,
                    installationId=connection.installation,
                    authorizationRevision=connection.authorization_revision, credentialRevision=connection.credential_revision,
                    project=project, targetCode=target_code, expected=expected, checkedAt=stamp, hostSessionId=s['sessionId'],
                    bridge=dict(pid=__import__('os').getpid(),startTime=session.server_start,
                                authorizationContract=AUTHORIZATION_CONTRACT),
                    mode=mode,currentStage=stage,
                    nextOperations=([dict(tool='kmad_read_matrix_guide',arguments=dict(section=stage)),
                        dict(tool='kmad_revision_read' if mode=='adopted' and stage=='matrix' else 'kmad_draft_read' if stage=='matrix' else 'kmad_'+reader_stage+'_read',
                             arguments=dict(expected=expected,**({'roundId':round_id} if round_id else {})),
                             purpose=connection.role+' current work; reader verifies currentness'+
                                ('; select or bind the intended round from Design' if reader_stage!=stage else ''))]
                        if project else ['Open an existing Project in Core','kmad_connection_check']))
                if common_owner is not None:
                    work = dict(
                        tool='kmad_work_read', arguments=dict(expected=expected),
                        purpose=' '.join(filter(None, (stage_purpose,
                            'Current work/submissions; optional complete definitions via kmad_draft_list(schemaFor=tool name). Add this connection auth when calling.'))),
                    )
                    result['nextOperations'] = [work]
                    if guide_section:
                        result['nextOperations'].append(dict(tool='kmad_read_matrix_guide', arguments=dict(section=guide_section),
                                                             purpose='Guide for the current work after checking the saved records.'))
                    from .project_work_views import STRATEGY_PLAN_GUIDE, strategy_plan_guide_candidate
                    if stage == 'plan' and strategy_plan_guide_candidate(common_owner.store, connection.role) is not None:
                        work['purpose'] = (
                            '保存記録に基づく案内です。まず現在の仕事を読み、採用Outcomeの現在性を確認してください。'
                            'work_readから確認できなければ通常の一覧（kmad_draft_list）で採用Outcomeの状態と理由を確認してください。'
                            '再確認が必要な間はPlan協議・提出依頼・FIX案内を保留してください。'
                            + ' ' + work['purpose']
                        )
                        result['nextOperations'].append(dict(
                            tool='kmad_read_matrix_guide', arguments=dict(section=STRATEGY_PLAN_GUIDE),
                            purpose=(
                                '基礎が現在有効なら、『Sと本人のPlan協議・所見処置』を読んでください。'
                                'Plan案がある場合は、現在版と基礎・条件の問題を正規の読取で確認してから本人と協議します。'
                            ),
                        ))
                if project is None: result['status'] = 'NO_PROJECT'
                if local_route_checks is not None:
                    ds.need(cancelled is None or not cancelled.is_set(), 'CANCELLED')
                    result['projectComparison'] = local_route_checks.comparison(connection, project)
                    if project is not None:
                        result['nextOperations'].insert(0, dict(tool='kmad_draft_list', arguments={},
                            purpose='Verify Project and role against this conversation before continuing work. Add your connection auth.'))
                record = dict(participantId=connection.participant, installationId=connection.installation,
                    contextRef=connection.participant,
                    authorizationRevision=connection.authorization_revision, credentialRevision=connection.credential_revision,
                    route=dict(sessionId=s['sessionId'],routingEpoch=s['routingEpoch'],project=project),
                    checkedAt=stamp, bridge=result['bridge'], error=None if project else 'NO_PROJECT')
                if getattr(runtime_paths, 'preview', None) and entry_route in ('local-stdio', 'tunnel-stdio', 'shared-https'):
                    record['entryRoute'] = entry_route
                # Projection failure must never block a successful authorization/read.
                try:
                    p = safe_path(session.path.parent / 'connection-observations.json')
                    raw = p.read_bytes() if p.exists() else None
                    old = ds.decode(raw) if raw else {}
                    if type(old) is not dict:old={}
                    records = old.get('participants', {}) if old.get('schemaVersion') == 2 and old.get('hostSessionId') == s['sessionId'] else {}
                    if type(records) is not dict:records={}
                    records = {k:v for k,v in records.items() if type(v) is dict and v.get('participantId') == k}
                    records[connection.participant] = record
                    publish(p, dict(schemaVersion=2,hostSessionId=s['sessionId'],participants=records),raw,lambda _:None)
                except (ds.DraftError, OSError, ValueError, TypeError, KeyError): pass
                if local_route_checks is not None and project is not None:
                    ds.need(cancelled is None or not cancelled.is_set(), 'CANCELLED')
                    local_route_checks.confirm(connection, s, project)
                return result
    except ds.DraftError as exc:
        if operation in ('plan_delta_preview','plan_delta_save') and hasattr(exc,'issues'):
            exc.validation_scope = 'first-failure'
        return dict(**exc.payload(), mode='blocked', expected=None)
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        ds.effect_started()
        return dict(ok=False,mode='blocked',expected=None,error=dict(code='CONNECTION_UNAVAILABLE',message='Connection could not be validated'))


def remote_owner(path, auth, operation, process_id, *, expected=None, fixed_read=None, runtime_paths=None):
    """Fresh authorization/route for volatile transfer and receipt ownership.

    This does not execute business operations or replace their own revalidation.
    Lock order and validation are shared with execute; only this control path has
    a one-second total lock acquisition budget. No cached authorization fallback.
    """
    import time
    deadline = time.monotonic() + 1
    def remaining():
        ds.need(time.monotonic() < deadline, 'TRY_LATER')
        return deadline-time.monotonic()
    ds.exact(auth, ('roleCode', 'expectedRole', 'contextRef'))
    registry = Registry(path)
    try:
        with registry.lock(timeout=remaining()):
            connection = registry.authenticate_code(auth['roleCode'], auth['expectedRole'], auth['contextRef'])
            registry.verify(connection, operation)
            session = ProjectSession(path, connection=connection,runtime_paths=runtime_paths)
            with locked(session.lockpath, timeout=remaining()):
                state, _ = session.load()
                if fixed_read is not None:
                    from .project_fixed_read import locator,acquire,record,OPERATIONS
                    locator(state,fixed_read)
                    if operation in OPERATIONS:
                        document,entry=acquire(session,state,operation,fixed_read,registry)
                        with locked(document.lockpath,timeout=remaining()):
                            document._load();record(session,state,document,entry,operation,fixed_read,registry)
                    else:ds.need(operation=='list','INVALID_INPUT')
                    return (process_id,connection.installation,connection.participant,connection.role,
                        connection.credential_revision,connection.authorization_revision,
                        state['sessionId'],'fixed',fixed_read['documentId'],ds.digest(fixed_read),1),None
                current = None
                if state['documentPath'] is not None:
                    document = session.document(state)
                    with locked(document.lockpath, timeout=remaining()):
                        document._load(); session.check(state, document)
                        current = session.expected(state, document)
                if expected is not None:
                    ds.need(current == expected, 'STALE')
                owner = (process_id, connection.installation, connection.participant, connection.role,
                         connection.credential_revision, connection.authorization_revision,
                         state['sessionId'], state['documentId'], state['projectId'], state['routingEpoch'])
                return owner, current
    except ds.DraftError as exc:
        if exc.code == 'BUSY':
            raise ds.DraftError('TRY_LATER') from None
        raise


def status(path, runtime_paths=None):
    registry = Registry(path); session = ProjectSession(path, runtime_paths=runtime_paths)
    with registry.lock():
        auth, _ = registry.load()
        with locked(session.lockpath):
            s, _ = session._load_state()
            try: projection = ds.decode(safe_path(session.path.parent / 'connection-observations.json').read_bytes())
            except (OSError, ds.DraftError, ValueError): projection = {}
            if type(projection) is not dict:projection={}
            preview = bool(getattr(runtime_paths, 'preview', None))
            if preview and (projection.get('schemaVersion') != 2 or projection.get('hostSessionId') != s['sessionId']):
                projection = {}
            records = projection.get('participants' if projection.get('schemaVersion') == 2 else 'roles', {})
            if type(records) is not dict:records={}
            current_outcome=None; project_readable=True
            if s['documentPath'] is not None:
                try:
                    d=session.document(s)
                    with d._locked():
                        d._load();session.check(s,d)
                        from .project_execution import authority
                        from .project_adoption import inspect
                        if inspect(d) == 'adopted':
                            # Match connection_check/execution.expected: an absent or
                            # non-current Outcome is not an unreadable Project.
                            try:current_outcome=authority(d)
                            except ds.DraftError:current_outcome=None
                except (ds.DraftError,OSError,ValueError,KeyError):project_readable=False
            result = []
            for pid, p in (auth or {}).get('participants', {}).items():
                state = '応答未確認'
                record = records.get(pid if projection.get('schemaVersion') == 2 else p['role'], {})
                if (type(record) is not dict or type(record.get('route',{})) is not dict or
                    (record.get('route',{}).get('project') is not None and type(record['route']['project']) is not dict) or
                    record.get('participantId') != pid):record={}
                if p['status'] != 'active': state = '失効'
                elif record.get('participantId') == pid:
                    if (not project_readable or not record.get('checkedAt') or record.get('contextRef') != pid or
                        'error' not in record or record['error'] not in (None, 'NO_PROJECT') or
                        projection.get('schemaVersion') != 2 or record.get('installationId') != auth['installationId'] or
                        type(record.get('bridge')) is not dict or
                        record['bridge'].get('authorizationContract') != AUTHORIZATION_CONTRACT or
                        projection.get('hostSessionId') != s['sessionId'] or
                        (preview and record['route'].get('sessionId') != s['sessionId']) or
                        record.get('authorizationRevision') != p['authorizationRevision'] or
                        record.get('credentialRevision') != p['credentialRevision']): state = '再確認必要'
                    elif record.get('route', {}).get('routingEpoch') != s['routingEpoch']: state = '対象変更・再読取り'
                    elif record.get('route', {}).get('sessionId') != s['sessionId']: state = '再確認必要'
                    elif any((record.get('route',{}).get('project') or {}).get(k) != s[k] for k in ('documentId','projectId')):state='対象変更・再読取り'
                    elif (record.get('route',{}).get('project') or {}).get('outcomeRef') != current_outcome:state='対象変更・再読取り'
                    else: state = 'Project未選択' if record.get('error') == 'NO_PROJECT' else '役割確認済み'
                verified = state in ('役割確認済み','Project未選択')
                past = preview and state == '対象変更・再読取り'
                row = dict(participantId=pid,name=p['name'],role=p['role'],state=state,
                    checkedAt=record.get('checkedAt') if not preview or verified or past else None,
                    bridge=record.get('bridge') if verified else None,
                    project=record.get('route',{}).get('project') if state=='役割確認済み' or past else None)
                if preview:
                    row['entryRoute'] = record.get('entryRoute') if verified or past else None
                result.append(row)
            return dict(ok=True,participants=result)
