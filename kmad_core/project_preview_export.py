"""Copy a selected Project's committed files as one recoverable folder."""

import hashlib
import os
from pathlib import Path
import shutil
import tempfile

from . import draft_store as ds
from .project_adoption import inspect_loaded
from .project_document import ProjectDocument, locked, publish, safe_path
from .project_location import check_folder, preview_restricted, project_directory_identity
from .project_work_store import Store


def recovery_folder(paths, document_id, project_id):
    return paths.root / 'preview-recovery' / document_id / project_id


def preserve_review_checks(session, expected, subject, checks):
    """Keep the renderer's checkbox state as recovery data only."""
    paths = session.runtime_paths
    ds.need(type(checks) is list and 0 < len(checks) <= 200, 'INVALID_INPUT')
    with locked(session.lockpath):
        state, _ = session.load()
        doc = session.document(state)
        with doc._locked():
            doc._load(validate_target=False)
            session.check(state, doc)
            current = session.expected(state, doc)
            ds.need(expected == current, 'STALE')
            conditions = Store(doc).resolve(subject).get('conditions', [])
            allowed = {(item['conditionId'], item['conditionDigest']) for item in conditions}
            recorded = set()
            for item in checks:
                ds.exact(item, ('conditionId', 'conditionDigest', 'checked'))
                key = (item['conditionId'], item['conditionDigest'])
                ds.need(key in allowed and key not in recorded and type(item['checked']) is bool, 'INVALID_INPUT')
                recorded.add(key)
            folder = recovery_folder(paths, current['documentId'], current['projectId'])
            paths.preview.directory(paths, folder)
            target = folder / (ds.digest(subject) + '.json')
            paths.check_path(target)
            previous = safe_path(target).read_bytes() if target.exists() else None
            value = dict(schemaVersion=1, inputType='unsubmitted-review-checkboxes', projectId=current['projectId'],
                         documentRevision=current['documentRevision'], subjectRef=subject, checks=checks)
            publish(target, value, previous, lambda saved: ds.need(saved == value, 'EXPORT_CHECK_FAILED'))
    return dict(ok=True)


def copy_file(paths, source, target):
    source = safe_path(source)
    target = safe_path(target)
    digest = hashlib.sha256()
    with source.open('rb') as origin, target.open('xb') as output:
        paths.check_path(source, origin)
        paths.check_path(target, output)
        while chunk := origin.read(1024 * 1024):
            digest.update(chunk)
            output.write(chunk)
        output.flush()
        os.fsync(output.fileno())
    with target.open('rb') as snapshot:
        paths.check_path(target, snapshot)
        ds.need(hashlib.file_digest(snapshot, 'sha256').digest() == digest.digest(), 'EXPORT_CHECK_FAILED')


def copy_sidecar(paths, source, target):
    paths.check_path(source)
    ds.safe_root(source)
    paths.preview.directory(paths, target)
    for item in source.iterdir():
        if item.name.endswith(('.lock', '.tmp', '.tmp.prior')):
            continue
        if item.is_dir():
            copy_sidecar(paths, item, target / item.name)
        else:
            copy_file(paths, item, target / item.name)


def export_project(session, destination, expected):
    paths = session.runtime_paths
    home = check_folder(paths, destination)
    identity = project_directory_identity(home)
    with locked(session.lockpath):
        state, _ = session.load()
        doc = session.document(state)
        with doc._locked():
            doc._load(validate_target=False)
            session.check(state, doc)
            ds.need(expected == session.expected(state, doc), 'STALE')
            ds.need(not home.is_relative_to(doc.data), 'PROTECTED_PROJECT_LOCATION')
            ds.need(inspect_loaded(doc, opening=True) != 'blocked', 'EXPORT_CHECK_FAILED')
            final = home / (doc.path.stem + ' - K-MAD-Core export')
            preview_restricted(paths, final)
            ds.need(not final.exists(), 'PROJECT_LOCATION_OCCUPIED')
            paths.check_path(home)
            # A failed staging directory is left under a distinct name for
            # diagnosis. It never replaces a previous successful export.
            staging = Path(tempfile.mkdtemp(prefix='.kmad-preview-export-', dir=home))
            preview_restricted(paths, staging)
            paths.check_path(staging)
            target = staging / doc.path.name
            copy_file(paths, doc.path, target)
            if doc.data.exists():
                copy_sidecar(paths, doc.data, Path(str(target) + '.data'))
            recovery = recovery_folder(paths, state['documentId'], state['projectId'])
            if recovery.is_dir():
                copy_sidecar(paths, recovery, staging / 'Preview recovery')
            copy = ProjectDocument(target)
            copy._load(validate_target=False)
            ds.need(copy._loaded_raw == doc._loaded_raw, 'EXPORT_CHECK_FAILED')
            ds.need(inspect_loaded(copy, opening=True) != 'blocked', 'EXPORT_CHECK_FAILED')
            if copy.document.get('schemaVersion') == 4:
                from .project_work_store import RECORD_HEADS
                store = Store(copy)
                for name in RECORD_HEADS:
                    for ref in store.manifest[name].values():
                        store.resolve(ref)
            ds.need(project_directory_identity(home) == identity, 'PROJECT_LOCATION_CHANGED')
            preview_restricted(paths, final)
            paths.check_path(staging)
            paths.check_path(final)
            os.rename(staging, final)  # The Windows operation does not overwrite.
            paths.check_path(final)
            return dict(ok=True, path=str(final / doc.path.name))
