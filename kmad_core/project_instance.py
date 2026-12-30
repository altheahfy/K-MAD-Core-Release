"""Opt-in Windows self-hosting pair. No path or slot is selected by a caller."""
import ctypes
from pathlib import Path

from . import draft_store as ds
from .project_document import safe_path
from .project_runtime_paths import normalized

SLOTS = ('stable', 'development')
MARKER = Path('.kmad-instance/identity.json')
BINDING = 'binding.json'
PENDING = 'preparing.json'
IDENTITY = ('schemaVersion', 'slot', 'instanceId')
FIELDS = (*IDENTITY, 'installationId', 'installRoot', 'projectParent')


def require(ok):
    ds.need(ok, 'SETUP_REQUIRED')


def present(path):
    try:
        path.lstat()
        return True
    except FileNotFoundError:
        return False


def directory(paths, value, *, new=False):
    p = Path(value)
    ds.safe_root(p)
    require(str(p) == str(value) and (new or p.is_dir()))
    require(ctypes.windll.kernel32.GetDriveTypeW(p.anchor) == 3)
    paths.check_path(p)
    return p


def read(paths, p, limit=65536):
    paths.check_path(p)
    with safe_path(p).open('rb') as stream:
        paths.check_path(p, stream)
        raw = stream.read(limit + 1)
    return ds.decode(raw, limit)


def identity(binding):
    return {key: binding[key] for key in IDENTITY}


def validate_identity(value):
    ds.exact(value, IDENTITY)
    require(type(value['schemaVersion']) is int and value['schemaVersion'] == 1)
    require(value['slot'] in SLOTS)
    ds.uid(value['instanceId'])


def validate_binding(value):
    ds.exact(value, FIELDS)
    validate_identity(identity(value))
    ds.uid(value['installationId'])
    for key in ('installRoot', 'projectParent'):
        require(type(value[key]) is str and Path(value[key]).is_absolute())


def base(home):
    return Path(home) / '.kmad-core' / 'instances'


def layout(home, binding):
    root = base(home) / binding['slot'] / binding['instanceId']
    return root / 'runtime', root / 'electron'


def disjoint(items):
    for i, p in enumerate(items):
        require(all(not (p.is_relative_to(q) or q.is_relative_to(p)) for q in items[:i]))


def recorded(value):
    """Validate recorded local names without touching another installation."""
    p = Path(value)
    require(p.is_absolute() and len(p.drive) == 2 and p.drive[0].isalpha()
            and str(p) == value and ':' not in value[2:] and '..' not in p.parts
            and all(not x.endswith((' ', '.')) for x in p.parts[1:]))
    return p


def validate_pair(paths, pair, *, new=False, active=None, missing=()):
    require(set(pair) == set(SLOTS))
    ids = set()
    roots = [base(paths.home), paths.home / '.kmad-core/runtime']
    for slot, b in pair.items():
        validate_binding(b)
        require(b['slot'] == slot)
        ids.update((b['instanceId'], b['installationId']))
        for key in ('installRoot', 'projectParent'):
            p = recorded(b[key])
            roots.append(p)
            if active is not None and slot != active:
                continue
            if slot == 'development' and key in missing:
                require(not present(p))
            else:
                directory(paths, p, new=new and key == 'projectParent')
    require(len(ids) == 4)
    disjoint(roots)


def discover(paths, install):
    """A missing marker at a registered root is never a legacy launch."""
    install = Path(install)
    root = base(paths.home)
    marker = install / MARKER
    marked = present(marker)
    if not present(root):
        require(not marked)
        return None
    directory(paths, root)
    if present(root / PENDING):
        pending = read(paths, root / PENDING)
        require(not marked and isinstance(pending, dict) and
                isinstance(pending.get('roots'), list) and
                normalized(install) not in {normalized(p) for p in pending['roots']})
    pair = {}
    for slot in SLOTS:
        folder = root / slot
        if present(folder):
            directory(paths, folder)
            if present(folder / BINDING):
                b = read(paths, folder / BINDING)
                validate_binding(b)
                require(b['slot'] == slot)
                pair[slot] = b
    matches = [b for b in pair.values() if normalized(b['installRoot']) == normalized(install)]
    if not marked and not matches:
        return None
    require(marked and len(matches) == 1)
    b = matches[0]
    validate_pair(paths, pair, active=b['slot'])
    require(install == Path(b['installRoot']))
    return verify_local(paths, b)


def verify_local(paths, b):
    """Verify one local installation after its pair and paths have been checked."""
    install = directory(paths, b['installRoot'])
    marker = install / MARKER
    local = read(paths, marker)
    validate_identity(local)
    require(local == identity(b))
    runtime, user = layout(paths.home, b)
    for p in (runtime, runtime / 'auth', user, user / 'session'):
        directory(paths, p)
    require(not any(user.glob('runtime-retired.*.pending')))
    safe_path(user / 'project-preferences.json')
    for p in (user / 'auth', user / 'project-session.json', user / 'runtime-retired.json',
              runtime / 'relocation.json', runtime / 'relocation-complete.json'):
        require(not present(p))
    from .project_participants import validate
    reg = read(paths, runtime / 'auth/current.json', 8 * 1024 * 1024)
    validate(reg)
    require(reg['installationId'] == b['installationId'])
    return b


def project_path(paths, path, *, source=False):
    if not source:
        from .project_location import check_place
        return check_place(paths, path)
    if getattr(paths, 'preview', None):
        from .project_location import check_folder, preview_restricted
        p = recorded(str(path))
        if p.is_dir():
            return check_folder(paths, p)
        preview_restricted(paths, p)
        safe_path(p)
        paths.check_path(p)
        return
    if not getattr(paths, 'binding', None):
        return
    p = Path(path)
    require(p.is_absolute() and '..' not in p.parts)
    parent = Path(paths.binding['projectParent'])
    require(p.parent == parent)
    directory(paths, parent)
    if p.is_dir():
        directory(paths, p)
        return
    safe_path(p)
    paths.check_path(p)


def probe_stopped(binding_file):
    """A registered bridge pins its binding file until process exit."""
    from ctypes import wintypes as w
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.CreateFileW.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, ctypes.c_void_p,
                                  w.DWORD, w.DWORD, w.HANDLE]
    kernel.CreateFileW.restype = w.HANDLE
    kernel.CloseHandle.argtypes = [w.HANDLE]
    handle = kernel.CreateFileW(str(safe_path(binding_file)), 0x80000000, 0, None, 3, 0, None)
    ds.need(handle != ctypes.c_void_p(-1).value, 'PROJECT_WINDOW_IN_USE')
    kernel.CloseHandle(handle)


def linked_target(dev, target, expected):
    """Only an actual linked worktree of the development repository, never a sibling by name."""
    from .project_source_scan import read_handle
    from .project_source_scan_git import metadata
    require((target / '.git').is_file() and (dev / '.git').exists())
    source, candidate = (metadata(root, None, None) for root in (dev, target))
    require(source and candidate and source['commonDirIdentity'] == candidate['commonDirIdentity'])
    common = Path(source['commonDir'])
    git = Path(candidate['gitDir'])
    require(Path(candidate['commonDir']) == common and git.parent == common / 'worktrees')
    with read_handle(git / 'gitdir', git) as stream:
        pointer = stream.read(4097)
    require(len(pointer) <= 4096)
    require(normalized(git / pointer.decode('utf-8').rstrip('\r\n')) == normalized(target / '.git'))
    if expected is not None:
        ds.need(candidate == expected, 'TARGET_ROOT_STALE')


def check_target(document, path, *, saved=False, expected=None, confirmed=False):
    paths = getattr(document, 'runtime_paths', None)
    if not getattr(paths, 'binding', None) or path is None:
        return
    target = recorded(str(path)) if saved else directory(paths, path)
    if getattr(paths, 'preview', None):
        from .project_location import preview_restricted
        preview_restricted(paths, target, target_root=True)
        return
    controls = base(paths.home)
    stable, dev = [read(paths, controls / k / BINDING) for k in SLOTS]
    disjoint([target, controls, paths.home / '.kmad-core/runtime', Path(stable['installRoot']),
              Path(stable['projectParent']), Path(dev['projectParent'])])
    development = Path(dev['installRoot'])
    if paths.binding['slot'] == 'stable' and target != development:
        disjoint([target, development])
        if saved:
            # Reading P must not require an online target. Recheck live links before use.
            require(confirmed and expected and
                    Path(expected['gitDir']).parent == Path(expected['commonDir']) / 'worktrees')
        else:
            linked_target(development, target, expected)


def server_name(binding):
    if not binding:
        return 'kmad-project'
    slot = 'preview' if binding['slot'] == 'preview' else binding['slot'][0]
    return 'kmad-common-' + slot + '-' + binding['installationId'][:8]


def describe(paths):
    b = paths.binding
    if not b:
        return None
    paths.validate(paths.session)
    if paths.preview:
        return dict(**identity(b), installRoot=b['installRoot'], userData=str(paths.user_data),
                    sessionPath=str(paths.session), serverName=server_name(b), preview=paths.preview.status(),
                    previewSource=paths.preview.source)
    return dict(**identity(b), installRoot=b['installRoot'], projectParent=b['projectParent'],
                userData=str(paths.user_data), sessionPath=str(paths.session),
                serverName=server_name(b))


if __name__ == '__main__':
    import sys
    require(sys.argv[1:] in ([], ['--prepare-preview']))
    from .project_runtime_paths import PUBLIC_PREVIEW_SOURCE, RuntimePaths
    source_entry = not sys.argv[1:] and PUBLIC_PREVIEW_SOURCE
    sys.stdout.buffer.write(ds.encode(describe(RuntimePaths.production(
        prepare_preview=source_entry or len(sys.argv) == 2))))
