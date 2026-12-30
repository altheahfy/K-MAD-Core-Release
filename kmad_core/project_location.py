"""Project storage paths and the existing installation protection input."""

from pathlib import Path, PureWindowsPath

from . import draft_store as ds, project_instance as instance
from .project_document import safe_path


PROTECTION = 'project-protection.json'
MAX_PROFILE = 65536


def pair_for(paths):
    root = instance.base(paths.home)
    pair = {slot: instance.read(paths, root / slot / instance.BINDING) for slot in instance.SLOTS}
    instance.validate_pair(paths, pair, active=paths.binding['slot'])
    instance.require(pair[paths.binding['slot']] == paths.binding)
    return pair


def relative_project(value):
    instance.require(type(value) is str)
    p = PureWindowsPath(value)
    instance.require(not p.anchor and bool(p.parts)
                     and '..' not in p.parts and p.suffix.lower() == '.kmad'
                     and all(':' not in part and not part.endswith((' ', '.')) for part in p.parts))
    return p


def validate_protection(value, pair, owner):
    ds.exact(value, ('schemaVersion', 'installations', 'installationId', 'projects'))
    instance.require(type(value['schemaVersion']) is int and value['schemaVersion'] == 1
                     and value['installations'] == {k: b['installationId'] for k, b in pair.items()}
                     and value['installationId'] == owner['installationId']
                     and isinstance(value['projects'], list) and len(value['projects']) <= 64)
    locations, documents, projects, identities = set(), set(), set(), set()
    for item in value['projects']:
        ds.exact(item, ('slot', 'path', 'documentId', 'projectId', 'basis') + (('retired',) if 'retired' in item else ()))
        if 'retired' in item:
            instance.require(item['retired'] is True)
        instance.require(item['slot'] in pair)
        path = relative_project(item['path'])
        document_id, project_id = item['documentId'], item['projectId']
        ds.uid(document_id)
        ds.uid(project_id)
        ds.exact(item['basis'], ('id', 'digest'))
        ds.text(item['basis']['id'], 512)
        from .project_revision import hexhash
        hexhash(item['basis']['digest'])
        key = (item['slot'], path)
        instance.require((document_id, project_id) not in identities)
        identities.add((document_id, project_id))
        if not item.get('retired'):
            instance.require(key not in locations and document_id not in documents and project_id not in projects)
            locations.add(key)
            documents.add(document_id)
            projects.add(project_id)


def protection(paths, pair):
    path = paths.root / PROTECTION
    try:
        if not instance.present(path):
            return None
        value = instance.read(paths, path, MAX_PROFILE)
        validate_protection(value, pair, paths.binding)
    except (OSError, ValueError, TypeError, KeyError):
        return None
    return value


def restricted(paths, pair, path):
    other = next(b for b in pair.values() if b['slot'] != paths.binding['slot'])
    reserved = (Path(other['projectParent']), instance.base(paths.home),
                paths.home / '.kmad-core' / 'runtime',
                *(Path(b['installRoot']) for b in pair.values()))
    ds.need(not any(path.is_relative_to(root) for root in reserved),
            'PROTECTED_PROJECT_LOCATION')


def preview_restricted(paths, path, *, target_root=False):
    reserved = [paths.preview.base, paths.preview.app_root, instance.base(paths.home), paths.home / '.kmad-core/runtime']
    for slot in instance.SLOTS:
        marker = instance.base(paths.home) / slot / instance.BINDING
        if instance.present(marker):
            binding = instance.read(paths, marker)
            instance.validate_binding(binding)
            ds.need(binding['slot'] == slot, 'SETUP_REQUIRED')
            reserved.extend(instance.recorded(binding[key]) for key in ('projectParent', 'installRoot'))
    candidate = Path(instance.normalized(path))
    for root in reserved:
        protected = Path(instance.normalized(root))
        ds.need(not candidate.is_relative_to(protected) and
                (not target_root or not protected.is_relative_to(candidate)), 'PROTECTED_PROJECT_LOCATION')


def project_directory_identity(path):
    from .project_target_binding import directory_identity

    path = ds.safe_root(path)
    return directory_identity(path, (2, 3), 'PROJECT_LOCATION_UNSUPPORTED')


def check_directory(paths, path):
    identity = project_directory_identity(path)
    if paths:
        paths.check_path(path)
    return identity


def check_folder(paths, value):
    path = instance.recorded(str(value))
    if getattr(paths, 'preview', None):
        preview_restricted(paths, path)
    elif getattr(paths, 'binding', None):
        pair = pair_for(paths)
        restricted(paths, pair, path)
        if protection(paths, pair) is None:
            ds.need(path == Path(paths.binding['projectParent']), 'PROJECT_LOCATION_SETUP_REQUIRED')
    check_directory(paths, path)
    return path


def check_place(paths, value):
    path = instance.recorded(str(value))
    ds.need(path.suffix.lower() == '.kmad', 'INVALID_INPUT')
    sidecar = Path(str(path) + '.data')
    if getattr(paths, 'preview', None):
        preview_restricted(paths, path)
        preview_restricted(paths, sidecar)
    elif getattr(paths, 'binding', None):
        pair = pair_for(paths)
        restricted(paths, pair, path)
        restricted(paths, pair, sidecar)
        if protection(paths, pair) is None:
            ds.need(path.parent == Path(paths.binding['projectParent']), 'PROJECT_LOCATION_SETUP_REQUIRED')

    parent_identity = check_directory(paths, path.parent)
    safe_path(path)
    if paths:
        paths.check_path(path)
    if instance.present(sidecar):
        check_directory(paths, sidecar)
    return parent_identity


def validate_new_destination(paths, value):
    """Reject protected and occupied destinations before candidate creation."""
    parent_identity = check_place(paths, value)
    path = Path(value)
    if getattr(paths, 'binding', None) and not getattr(paths, 'preview', None):
        pair = pair_for(paths)
        profile = protection(paths, pair)
        if profile is not None:
            ds.need(not any(
                not item.get('retired')
                and path == Path(pair[item['slot']]['projectParent']) / relative_project(item['path'])
                for item in profile['projects']
            ), 'PROTECTED_PROJECT')
    ds.need(not instance.present(path) and not instance.present(Path(str(path) + '.data')),
            'PROJECT_LOCATION_OCCUPIED')
    return parent_identity


def check_identity(paths, path, document):
    if not paths or not paths.binding:
        return
    if getattr(paths, 'preview', None):
        origin = (document.get('adoptionRef') or {}).get('documentPath')
        if origin:
            preview_restricted(paths, origin)
        return
    pair = pair_for(paths)
    profile = protection(paths, pair)
    origin = (document.get('adoptionRef') or {}).get('documentPath')
    if profile is None:
        # Before activation (or if its input is lost), preserve the legacy own
        # location, but refuse adopted copies known to originate in the other slot.
        if origin:
            other = next(b for b in pair.values() if b['slot'] != paths.binding['slot'])
            ds.need(not Path(origin).is_relative_to(other['projectParent']), 'PROTECTED_PROJECT')
        return
    protected = False
    for item in profile['projects']:
        location = Path(pair[item['slot']]['projectParent']).joinpath(relative_project(item['path']))
        document_matches = document['documentId'] == item['documentId']
        project_matches = document['workspace']['selectedProjectId'] == item['projectId']
        if item.get('retired'):
            protected |= document_matches or project_matches
            continue
        if document_matches or project_matches or path == location:
            if document_matches and project_matches and path == location and paths.binding['slot'] == item['slot']:
                return
            protected = True
    ds.need(not protected, 'PROTECTED_PROJECT')

