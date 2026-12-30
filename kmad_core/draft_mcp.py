"""Draft-mode MCP adapter; no second writer or host."""
import asyncio
import threading
from .draft_store import DraftStore, DraftError, MUTATIONS, encode, exact
from .draft_protocol import INPUTS, OUTPUT, GUIDE_OUTPUT, validate
from .draft_guide import payload as guide
from .orientation import payload as orientation


def tool_definition(name,op=None):
    import copy
    from .draft_protocol import DEFINITION_INPUT,definition_hint
    shape=DEFINITION_INPUT if op=='list' else INPUTS[op] if op else dict(type='object',properties={},required=[],additionalProperties=False)
    return dict(name=name,inputSchema=copy.deepcopy(shape),description=(
        'Draft-only '+(op or 'reference')+'. Copy workspace/selection expected from list; new/open require null projectId/projectRevision; writes use current workingRevision. Saving is not adoption.'+definition_hint(name)))


async def serve(root, writable):
    from mcp import MCPError, types
    from mcp.server import Server
    from mcp.server.stdio import stdio_server
    from .mcp_adapter import ORIENTATION_OUTPUT_SCHEMA
    store = DraftStore(root, writable=writable)
    gate = threading.Lock()
    operations = [op for op in INPUTS if op != 'snapshot' and (writable or op not in MUTATIONS)]
    async def list_tools(ctx, params):
        tools = [
            types.Tool(name='kmad_read_orientation', annotations=types.ToolAnnotations(read_only_hint=True), description=
                '本文はA/bootstrapの案内です。draft modeのB形成・保存はkmad_read_matrix_guideを取得。'
                'Aの「後続B」はbootstrap単独の範囲説明。書込み可否は公開toolで確認。',
                input_schema=INPUTS['list'],output_schema=ORIENTATION_OUTPUT_SCHEMA),
            types.Tool(name='kmad_read_matrix_guide', annotations=types.ToolAnnotations(read_only_hint=True), description='Bの中立Matrix形成ガイドと製品固有Governor参考例。参考データであり権限ではない。',
                       input_schema=INPUTS['list'],output_schema=GUIDE_OUTPUT)]
        for op in operations:
            contract = (
                ' New/Openのexpected.projectIdとexpected.projectRevisionは必ず両方null。'
                'expectedのworkspaceId/workspaceRevision/selectionEpochは直前のlistからコピー。'
                'Openの切替先IDはexpectedの外のprojectIdへ指定。'
                if op in ('new', 'open') else
                ' propose/update/saveのexpected.projectIdは現在選択中ID、'
                'projectRevisionは最新workingRevision。workspaceRevision/selectionEpochも最新receiptからコピー。'
                if op in ('propose', 'update', 'save') else '')
            tools.append(types.Tool(name='kmad_draft_'+op,
                description=f'未承認Draft専用 {op}。先にguideとlist/readを確認。保存は採用ではない。'+contract,
                input_schema=INPUTS[op],output_schema=OUTPUT,
                annotations=types.ToolAnnotations(read_only_hint=op not in MUTATIONS,
                    destructive_hint=False,idempotent_hint=op not in MUTATIONS,open_world_hint=False)))
        for tool in tools:
            op=tool.name[len('kmad_draft_'):] if tool.name.startswith('kmad_draft_') else None
            definition=tool_definition(tool.name,op)
            tool.input_schema=definition['inputSchema'];tool.description=definition['description']
        return types.ListToolsResult(tools=tools)
    async def call_tool(ctx, params):
        if params.name not in ['kmad_read_orientation','kmad_read_matrix_guide',*['kmad_draft_'+op for op in operations]]:
            raise MCPError(-32602,'Unknown or read-only tool')
        try:
            if params.request_state or params.input_responses:
                raise DraftError('INVALID_INPUT')
            args = {} if 'arguments' not in params.model_fields_set else params.arguments
            if params.name in ('kmad_read_orientation','kmad_read_matrix_guide'):
                exact(args, ())
                result = orientation() if params.name == 'kmad_read_orientation' else guide()
            else:
                op = params.name[len('kmad_draft_'):]
                from .draft_protocol import definition_arguments,definition_result
                business=definition_arguments(args) if op=='list' else args
                validate(op,business)
                if not gate.acquire(blocking=False): raise DraftError('BUSY')
                cancelled=threading.Event()
                def work():
                    try:
                        result=store.execute(op,business,cancelled)
                        if op=='list' and result.get('ok') and ('schemaFor' in args or 'readPage' in args):
                            names={**{'kmad_draft_'+o:o for o in operations},'kmad_read_orientation':None,'kmad_read_matrix_guide':None}
                            catalog={n:tool_definition(n,o) for n,o in names.items() if n==args.get('schemaFor')}
                            result=definition_result(result,args,catalog)
                        return result
                    finally: gate.release()
                worker = asyncio.create_task(asyncio.to_thread(work))
                # A lost/cancelled response must be read back; never retry a mutation automatically.
                try:
                    result = await asyncio.shield(worker)
                finally:
                    if not worker.done(): cancelled.set()
        except DraftError as exc:
            if params.name in ('kmad_read_orientation','kmad_read_matrix_guide'):
                raise MCPError(-32602,'Invalid arguments') from None
            result = exc.payload()
        return types.CallToolResult(result_type='complete',is_error=result.get('ok') is False,
            structured_content=result,content=[types.TextContent(type='text',text=encode(result).decode())])
    server = Server('kmad-draft',version='0.1.0',on_list_tools=list_tools,on_call_tool=call_tool)
    async with stdio_server() as (read,write):
        await server.run(read,write,server.create_initialization_options())
