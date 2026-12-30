"""Fixed tool set for GUI-selected Project. No selection or adoption tools."""
import asyncio
import threading
from . import draft_store as ds
from .project_session import ProjectSession
from .project_protocol import INPUTS, OUTPUT, REVISION_WRITES, DECISION_WRITES, PLAN_WRITES as PLAN_OPERATIONS, DESIGN_WRITES, IMPLEMENTATION_WRITES, COMPLETION_WRITES
from .project_guide import payload as guide, INPUT as GUIDE_INPUT, PROJECT_GUIDE_OUTPUT, DESCRIPTION as GUIDE_DESCRIPTION
from .project_revision_review import LABEL_NOTICE
from .orientation import payload as orientation
from . import project_connection_guide as connection_guide


def operations_for(writable, role=None, common_roles=False):
    from .project_participants import HANDOFF_WRITES, WRITES, PRE_WRITES, PLAN_WRITES, DESIGN_WRITES as ROLE_DESIGN_WRITES, IMPLEMENTATION_WRITES as ROLE_IMPLEMENTATION_WRITES, COMPLETION_WRITES as ROLE_COMPLETION_WRITES
    from .project_work_schema import OPERATIONS, WRITES as COMMON_WRITES, allowed as common_allowed
    writes = {'update', 'save', *REVISION_WRITES, *DECISION_WRITES, *WRITES}
    allowed = writes if common_roles else (PRE_WRITES[role] | PLAN_WRITES[role] | ROLE_DESIGN_WRITES[role] | ROLE_IMPLEMENTATION_WRITES[role] | ROLE_COMPLETION_WRITES[role] | HANDOFF_WRITES | {'target_write'}) if role else set()
    if role: allowed = allowed | {op for op in COMMON_WRITES if common_allowed(role,op)}
    return {('kmad_read_cognition' if op == 'cognition' else 'kmad_' + op if op in OPERATIONS or op.startswith(('target_', 'revision_', 'assessment_', 'outcome_', 'plan_', 'design_', 'implementation_', 'completion_', 'handoff_')) else 'kmad_draft_' + op): op
            for op in INPUTS if (op in OPERATIONS or op in ('list','read','propose','update','save','target_read','target_write','plan_source_scan','cognition')) and (op not in writes or op in allowed) and
            (not op.startswith('handoff_') or role is not None or common_roles) and
            (op != 'plan_delta_preview' or role == 'author' or common_roles)}


def tool_definition(name,op=None,*,common_roles=False):
    """Shared by tools/list and optional list selection; no alternate schema."""
    import copy
    from .draft_protocol import definition_hint
    from .project_protocol import public_input
    from .project_connection import input_schema
    if name=='kmad_read_orientation':
        shape=dict(type='object',properties=dict(textFormat=dict(enum=['json','readable'],description='Optional output format; default json.')),required=[],additionalProperties=False)
        description='Bootstrap reference; use the current project role and guide index for workflow.'
    elif name=='kmad_read_matrix_guide':shape=GUIDE_INPUT;description=GUIDE_DESCRIPTION
    elif name=='kmad_read_connection_guide':shape=connection_guide.INPUT;description=connection_guide.DESCRIPTION
    else:
        shape=public_input(op,display=True) if op in INPUTS else dict(type='object',properties={},required=[],additionalProperties=False)
        if common_roles:shape=input_schema(shape)
        description=('Read expected: list.expected. Write expected: work_read.workData.expected. Saving is not Operator approval. '+op+'.')
    from .project_protocol import share_transport_input
    return dict(name=name,description=description+definition_hint(name),inputSchema=share_transport_input(shape,op))


async def serve(path, writable, selector=None, expected_role=None, *, common_roles=False, runtime_paths=None, remote_o1_o9=False):
    if remote_o1_o9:
        ds.need(not writable and selector is None and expected_role is None, 'INVALID_INPUT')
        from .project_remote import serve as remote_serve
        return await remote_serve(path, runtime_paths=runtime_paths)
    # The historical project argv is the common code path too. Flags are not authority.
    common_roles = selector is None
    from mcp import MCPError, types
    from mcp.server import Server
    from .project_stdio import project_stdio as stdio_server
    from .mcp_adapter import ORIENTATION_OUTPUT_SCHEMA
    from .project_participants import Registry
    from .project_runtime_paths import RuntimePaths
    setup_error = False
    try:
        runtime_paths = runtime_paths or RuntimePaths.production()
        if getattr(runtime_paths, 'preview', None):
            ds.need(common_roles and not writable, 'SETUP_REQUIRED')
        if getattr(runtime_paths, 'binding', None):
            runtime_paths.bind_bridge(path)
        elif selector is not None:
            runtime_paths.validate(path)
    except (OSError, ValueError):
        setup_error = True
    registry = Registry(path)
    connection = registry.connect(selector, expected_role) if selector is not None and not setup_error else None
    session = ProjectSession(path, writable=writable, connection=connection, runtime_paths=runtime_paths) if not setup_error else None
    gate = threading.Lock()
    operations = operations_for(False, connection.role if connection else None, common_roles)
    if common_roles: operations['kmad_connection_check'] = 'connection_check'
    from .project_connection import LocalRouteChecks, input_schema, execute as common_execute
    local_route_checks = (LocalRouteChecks()
                          if common_roles and not setup_error and getattr(runtime_paths, 'host_session_id', None) else None)
    async def list_tools(ctx, params):
        if connection is not None:
            with registry.lock(): registry.verify(connection)
        result = [types.Tool(name='kmad_read_orientation', annotations=types.ToolAnnotations(read_only_hint=True), input_schema=dict(type='object',properties=dict(textFormat=dict(enum=['json','readable'])),additionalProperties=False),
                            description='A/bootstrapの参考案内。現在の工程はkmad_read_matrix_guideのsection="index"から選びます。'),
                  types.Tool(name='kmad_read_matrix_guide', annotations=types.ToolAnnotations(read_only_hint=True), input_schema=GUIDE_INPUT,
                            description=GUIDE_DESCRIPTION)]
        result.append(types.Tool(name='kmad_read_connection_guide', input_schema=connection_guide.INPUT,
            description=connection_guide.DESCRIPTION,
            annotations=types.ToolAnnotations(read_only_hint=True, destructive_hint=False,
                                              idempotent_hint=True, open_world_hint=False)))
        for name, op in operations.items():
            from .project_protocol import public_input, public_output
            from .project_work_schema import OPERATIONS as COMMON, WRITES as COMMON_WRITES
            declared_input = public_input(op,display=True) if op in INPUTS else dict(type='object',properties={},required=[],additionalProperties=False)
            result.append(types.Tool(name=name, input_schema=input_schema(declared_input) if common_roles else declared_input, output_schema=dict(type='object') if op=='connection_check' else public_output(op),
                description=('共通契約1。read expectedはlistのexpected、write expectedはwork_readのworkData.expected。現inputSchemaと役割ガイドに従います。保存と本人の決定は別です。' if op in COMMON else
                    'Targetの普通file操作。listのtargetCode.fileScopeをscopeへそのまま渡す。役割と選択済み範囲内のみ。正式登録・承認とは別。guide section=reference/files。' if op in ('target_read','target_write') else
                    'GUIが選択したProjectの'+op+'。listのmodeとexpectedを確認し、直前のexpectedを編集せず使います。共通の現在業務はwork_readへ。初期Draft保存は採用ではありません。'),
                annotations=types.ToolAnnotations(read_only_hint=op not in COMMON_WRITES and op not in ('update','save',*REVISION_WRITES,*DECISION_WRITES,*PLAN_OPERATIONS,*DESIGN_WRITES,*COMPLETION_WRITES, *IMPLEMENTATION_WRITES, 'handoff_publish', 'target_write'),
                    destructive_hint=False,idempotent_hint=op not in COMMON_WRITES and op not in ('update','save',*REVISION_WRITES,*DECISION_WRITES,*PLAN_OPERATIONS,*DESIGN_WRITES,*COMPLETION_WRITES, *IMPLEMENTATION_WRITES, 'handoff_publish', 'target_write'),open_world_hint=False)))
        for tool in result:
            definition=tool_definition(tool.name,operations.get(tool.name),common_roles=common_roles)
            tool.input_schema=definition['inputSchema'];tool.description=definition['description']
        return types.ListToolsResult(tools=result)
    async def call_tool(ctx, params):
        from .project_participants import WRITES
        op = operations.get(params.name, {'kmad_read_orientation':'orientation', 'kmad_read_matrix_guide':'guide', 'kmad_read_connection_guide':'connection_guide'}.get(params.name, 'unknown'))
        with ds.operation_effect(op, write=op in WRITES, entry='role-stdio'):
            return await call_tool_scoped(ctx, params)

    async def call_tool_scoped(ctx, params):
        from .project_plan_read import display_arguments, bounded_result
        format_mode = 'json'
        from .project_stdio import DUPLICATE_TOOL
        if params.name == DUPLICATE_TOOL:
            raise MCPError(-32602, 'Duplicate JSON member in Plan delta request.')
        if params.name not in {*operations,'kmad_read_orientation','kmad_read_matrix_guide','kmad_read_connection_guide'}:
            raise MCPError(-32602, 'Unknown tool. Use the existing Project connection with per-call role authorization; native decisions are not MCP tools.')
        try:
            ds.need(not params.request_state and not params.input_responses)
            args = {} if 'arguments' not in params.model_fields_set else params.arguments
            if params.name in operations:
                ds.need(type(args) is dict, 'INVALID_INPUT')
                format_mode, args = display_arguments(operations[params.name], args)
            if params.name not in operations:
                static_op={'kmad_read_orientation':'orientation','kmad_read_matrix_guide':'guide','kmad_read_connection_guide':'connection_guide'}[params.name]
                format_mode,args=display_arguments(static_op,args)
                if params.name == 'kmad_read_connection_guide':
                    value = connection_guide.payload(args)
                elif params.name == 'kmad_read_matrix_guide':
                    value = guide(args)
                else:
                    ds.exact(args, ())
                    value = orientation()
            else:
                ds.need(gate.acquire(blocking=False), 'BUSY', 'Not executed. Retry identical arguments after 250ms; at most 3 retries (250/500/1000ms).')
                cancelled = threading.Event()
                operation_scope=ds._effect.get()
                if operation_scope:operation_scope.worker_owned=True
                def work():
                    from .project_plan_read import MCP_READ
                    read_token = MCP_READ.set(True)
                    try:
                        ds.need(not setup_error, 'SETUP_REQUIRED', 'Runtime setup could not be verified. Check the Core connection guide and native profile; restart after correcting setup. Do not reissue role codes.')
                        if local_route_checks is None:
                            runtime_paths.validate(path)
                        with runtime_paths.guard():
                            from .draft_protocol import definition_arguments,definition_result
                            is_list=operations[params.name]=='list'
                            business=definition_arguments(args) if is_list else args
                            result = (common_execute(path, operations[params.name], business, cancelled,
                                      runtime_paths=runtime_paths, local_route_checks=local_route_checks, entry_route='local-stdio')
                                      if common_roles else session.execute(operations[params.name], business, cancelled))
                            if is_list and result.get('ok') and ('schemaFor' in args or 'readPage' in args):
                                names={**operations,'kmad_read_orientation':None,'kmad_read_matrix_guide':None,'kmad_read_connection_guide':None}
                                result=definition_result(result,args,{n:tool_definition(n,o,common_roles=common_roles) for n,o in names.items() if n==args.get('schemaFor')})
                        if result.get('ok') and operations[params.name] == 'connection_check':
                            result['bridge']['effectiveSessionPath'] = str(runtime_paths.resolve(path))
                        if result.get('error',{}).get('code') == 'BUSY':
                            result['error'].update(code='OPERATION_LOCK_BUSY',message='Storage is busy. Stop and read back the operation state before retrying.')
                        return result
                    except ds.DraftError as exc:
                        return dict(**exc.payload(),mode='blocked',expected=None)
                    finally:
                        MCP_READ.reset(read_token)
                        gate.release()
                        if operation_scope:
                            from .project_diagnostics import emit
                            emit(operation_scope,'worker-finished',terminal=True)
                worker = asyncio.create_task(asyncio.to_thread(work))
                try: value = await asyncio.shield(worker)
                finally:
                    if not worker.done(): cancelled.set()
        except ds.DraftError as exc:
            if params.name not in operations: raise MCPError(-32602, 'Invalid arguments') from None
            value = dict(**exc.payload(), mode='blocked', expected=None)
        from .project_diagnostics import finalize
        from .project_plan_read import bounded_result
        op = operations.get(params.name, static_op if 'static_op' in locals() else 'unknown')
        return bounded_result(types, finalize(value, op), format_mode, operation=op)
    server = Server('kmad-project',version='0.1.0',on_list_tools=list_tools,on_call_tool=call_tool)
    async with stdio_server() as (read,write):
        await server.run(read,write,server.create_initialization_options())
