"""Host attribution carried in the same publication as its content.

Declared contributor/lineage fields remain untrusted labels. This module never
uses them to remove a known writer or to authenticate a legacy contribution.
"""
import copy
from . import draft_store as ds


def empty(unknown=False):
    return dict(contributors=[], unknown=unknown)


def validate(value):
    ds.exact(value, ('contributors', 'unknown'))
    ds.need(type(value['unknown']) is bool and type(value['contributors']) is list)
    ds.need(value['contributors'] == sorted(set(value['contributors'])))
    for item in value['contributors']:
        ds.need(type(item) is str and len(item.split(':')) == 2)
        for part in item.split(':'): ds.uid(part)


def key(provenance):
    return provenance['installationId'] + ':' + provenance['participantId']


def merge(*values):
    result = empty()
    for v in values:
        validate(v)
        result['contributors'] = sorted(set(result['contributors']) | set(v['contributors']))
        result['unknown'] |= v['unknown']
    return result


def from_route(route):
    return copy.deepcopy(route['hostLineage']) if 'hostLineage' in route else empty(True)


def current(d):
    from . import project_revision as rev, project_decisions as dec
    result = copy.deepcopy(d.document.get('participantHistory', empty(True)))
    if d.document['adoptionRef'] is None: return result
    c, _ = rev.control(d)
    if c:
        for prov in rev.saved(d, c)['saveProvenance']:
            result = merge(result, from_route(prov['observedRoute']))
    state = rev.current(d); controls, _ = dec.control(d, state)
    for kind in ('assessment', 'outcome'):
        ref = controls[kind+'Head']
        if ref:
            result = merge(result, from_route(dec.load_proposal(d, state, ref, kind)['routeProvenance']))
    execution = d.document.get('execution')
    if execution: result = merge(result, execution['lineage'])
    return result


def stamp(d, route, context, contribution=True):
    value = current(d)
    if context is None:
        value = merge(value, empty(True))
    else:
        provenance = context.provenance()
        if contribution:
            value = merge(value, dict(contributors=[key(provenance)], unknown=False))
        route = dict(route, participant=provenance)
    return dict(route, hostLineage=value)


def independent(lineage, context):
    validate(lineage)
    ds.need(context is not None and not lineage['unknown'], 'INDEPENDENCE_UNKNOWN')
    ds.need(key(context.provenance()) not in lineage['contributors'], 'CONTRIBUTOR_REVIEW_DENIED')
