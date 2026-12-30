"""Public MCP entry. It never receives the Electron private inherited pipe."""
from pathlib import Path
import os
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
if '--remote-o1-o9' in sys.argv[1:]:
    from kmad_core.remote_environment import clear_parent_credentials
    clear_parent_credentials()
from kmad_core.mcp_adapter import main

if __name__ == '__main__':
    raise SystemExit(main())
