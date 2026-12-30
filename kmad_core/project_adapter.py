"""Product-neutral declarative adapter; no module or executable input."""
from pathlib import Path
from . import draft_store as ds
from .definitions import Definition, Element, Process, Cell, make_cell_key, validate_shape
from .project_document import safe_path, validate_origin
from .validation import is_utc_timestamp


def validate_source(value):
    v2 = type(value) is dict and type(value.get('schemaVersion')) is int and value['schemaVersion'] == 2
    ds.exact(value, ('kind', 'schemaVersion', 'projectId', 'documentId', 'documentPath',
                     'sourceRevision', 'sourceContentDigest', 'origin', 'content') +
             (('definitionId', 'definitionRevision') if v2 else ('acceptedAt', 'acceptedBy')))
    ds.need(value['kind'] == 'kmad-project-definition')
    if not v2: ds.version(value['schemaVersion'])
    ds.uid(value['projectId']); ds.uid(value['documentId'])
    ds.integer(value['sourceRevision']); ds.text(value['documentPath'])
    if v2:
        ds.need(value['definitionId'] == 'definition-' + value['documentId'])
        ds.integer(value['definitionRevision'])
    else:
        ds.text(value['acceptedAt']); ds.text(value['acceptedBy'])
        ds.need(is_utc_timestamp(value['acceptedAt']))
    ds.need(Path(value['documentPath']).is_absolute())
    validate_origin(value['origin'])
    ds.content(value['content'])
    ds.need(value['sourceContentDigest'] == ds.digest(value['content']), 'INVALID_DEFINITION')
    ds.need(len(ds.encode(value)) <= 3 * 1024 * 1024, 'SIZE_LIMIT')


class ProjectDefinitionAdapter:
    component_id = 'kmad.project-definition.v1'

    def __init__(self, source_path, project_id):
        self.path = safe_path(source_path)
        # Instance provenance is immutable; self.path alone routes physical reads.
        self.project_id = project_id
        source = self.legacy_source()
        self.definition_source = str(Path(source['documentPath'] + '.data') / 'definition.json')

    def legacy_source(self):
        try:
            with safe_path(self.path).open('rb') as stream:
                value = ds.decode(stream.read(3 * 1024 * 1024 + 1), 3 * 1024 * 1024)
            validate_source(value)
        except (ds.DraftError, OSError) as exc:
            raise ds.DraftError('INVALID_DEFINITION') from exc
        ds.need(value['projectId'] == self.project_id, 'IDENTITY_MISMATCH')
        return value

    def source(self):
        from .project_revision import adapter_source
        return adapter_source(self)

    def load(self):
        source = self.source()
        c = source['content']
        definition = Definition(ds.digest(source),
            tuple(Element(a['id'], a['name']) for a in c['capabilities']),
            tuple(Process(a['id'], a['name']) for a in c['processes']),
            tuple(Cell(make_cell_key(x['capabilityId'], x['processId']), x['capabilityId'],
                       x['processId'], x['meaning'], dict(x))
                  for x in c['cells'] if x['applies'] == 'YES'))
        validate_shape(definition)
        return definition


class ProjectPanelValidator:
    component_id = 'kmad.project-panel.v1'

    def validate(self, payload):
        ds.exact(payload, ())
