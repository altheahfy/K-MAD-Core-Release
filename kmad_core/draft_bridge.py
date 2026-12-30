"""Trusted installation entry. One JSON operation OR explicit MCP stdio, never both."""
import argparse
import os
from pathlib import Path
import sys

# -I removes cwd/PYTHONPATH/user site. Only this installation is added.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from kmad_core.draft_store import DraftStore, DraftError, decode, encode, exact, WIRE_LIMIT
from kmad_core.draft_protocol import validate


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument('--mcp-stdio', action='store_true')
    parser.add_argument('--draft-workspace', required=True)
    parser.add_argument('--allow-draft-writes', action='store_true')
    flags = [a.split('=')[0] for a in sys.argv[1:] if a.startswith('--')]
    if len(flags) != len(set(flags)):
        parser.error('duplicate argument')
    args = parser.parse_args()
    if args.mcp_stdio:
        from kmad_core.mcp_adapter import main as mcp_main
        sys.argv = [sys.argv[0], '--draft-workspace', args.draft_workspace]
        if args.allow_draft_writes: sys.argv.append('--allow-draft-writes')
        return mcp_main()
    try:
        request = decode(sys.stdin.buffer.read(WIRE_LIMIT+1))
        exact(request, ('operation','arguments'))
        validate(request['operation'], request['arguments'])
        store = DraftStore(args.draft_workspace, writable=args.allow_draft_writes)
        result = store.execute(request['operation'], request['arguments'])
    except DraftError as exc:
        result = exc.payload()
    except (OSError, ValueError, TypeError, KeyError):
        result = DraftError('INVALID_INPUT').payload()
    output = encode(dict(protocolVersion=1, result=result))
    if len(output) > WIRE_LIMIT:
        output = encode(dict(protocolVersion=1, result=DraftError('SIZE_LIMIT').payload()))
    sys.stdout.buffer.write(output)
    sys.stdout.buffer.flush()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
