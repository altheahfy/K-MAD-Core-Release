"""Read-only Serve inspection. D1=B: never invoke apply, off or config writers."""
import copy
import hashlib
import os
import subprocess
from pathlib import Path

from . import draft_store as ds
from .project_remote_http import validate_binding


def classify(binding, value):
    validate_binding(binding)
    base = dict(ok=True, state='unsupported', reason='UNKNOWN_SERVE_STRUCTURE',
                bindingId=binding['bindingId'], endpoint='https://'+binding['host']+binding['path'],
                command=None, snapshotDigest=None, unrelatedDigest=None, writesEnabled=False)
    if type(value) is not dict: return base
    base['snapshotDigest'] = hashlib.sha256(ds.encode(value)).hexdigest()
    if set(value) - {'TCP', 'Web', 'AllowFunnel'}: return base
    tcp, web, funnel = (value.get(k, {}) for k in ('TCP','Web','AllowFunnel'))
    if not all(type(v) is dict for v in (tcp,web,funnel)): return base
    if any(type(v) is not dict or set(v) - {'HTTP','HTTPS','TCPForward','TerminateTLS'} for v in tcp.values()): return base
    if any(v is not False for v in funnel.values()): return base
    if any(type(v) is not dict or set(v) != {'Handlers'} or type(v['Handlers']) is not dict for v in web.values()): return base
    host = binding['host']+':443'
    handlers = web.get(host, {}).get('Handlers', {})
    path = binding['path']; target = 'http://127.0.0.1:'+str(binding['port'])+path
    if '443' in tcp and tcp['443'] != {'HTTPS': True}:
        return {**base, 'state':'conflict', 'reason':'PORT_IN_USE'}
    for route in handlers:
        if type(route) is not str or not route.startswith('/'): return base
        # Tailscale 1.104.7 getServeHandler selects the exact mount before '/'.
        # Exempt only the canonical root fallback; retain other overlap holds.
        if route == '/':
            root = handlers[route]
            if (type(root) is not dict or len(root) != 1 or
                    next(iter(root)) not in ('Proxy', 'Path', 'Text') or
                    not isinstance(next(iter(root.values())), str) or not next(iter(root.values()))): return base
            continue
        if route != path and (path.startswith(route.rstrip('/')+'/') or route.startswith(path.rstrip('/')+'/')):
            return {**base, 'state':'conflict', 'reason':'OVERLAPPING_PATH'}
    row = handlers.get(path)
    state = 'absent' if row is None else 'same' if row == {'Proxy':target} and tcp.get('443') == {'HTTPS':True} else 'conflict'
    other = copy.deepcopy(value)
    if host in other.get('Web', {}):
        other['Web'][host]['Handlers'].pop(path, None)
        if not other['Web'][host]['Handlers']: del other['Web'][host]
    # The requested route may introduce its own HTTPS listener; omit that exact
    # listener only, while retaining all other ports and every unrelated route.
    if other.get('TCP', {}).get('443') == {'HTTPS':True}: other['TCP'].pop('443')
    other = {k:v for k,v in other.items() if v}
    return {**base, 'state':state, 'reason':None if state != 'conflict' else 'PATH_IN_USE',
            'unrelatedDigest':hashlib.sha256(ds.encode(other)).hexdigest(),
            'command':('tailscale serve --bg --https=443 --set-path='+path+' '+target) if state=='absent' else None}


def inspect(binding):
    # Trusted native installation location, never PATH/cwd or an AI-supplied executable.
    executable = Path(os.environ.get('ProgramFiles', 'C:/Program Files'))/'Tailscale/tailscale.exe'
    if not executable.is_file():
        return dict(ok=True,state='unsupported',reason='TAILSCALE_NOT_INSTALLED',bindingId=binding['bindingId'],writesEnabled=False)
    try:
        # Only the read-only subcommand is possible. Never return raw config/stderr.
        result = subprocess.run([str(executable),'serve','status','--json'],capture_output=True,
            timeout=5,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),check=False)
        if result.returncode or len(result.stdout)>1024*1024: raise ValueError('status')
        return classify(binding, ds.decode(result.stdout))
    except (OSError, ValueError, subprocess.TimeoutExpired, ds.DraftError):
        return dict(ok=True,state='unsupported',reason='SERVE_STATUS_UNAVAILABLE',bindingId=binding['bindingId'],writesEnabled=False)
