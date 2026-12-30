"""Native display projections only; immutable records and decision packets unchanged."""
from . import project_execution as plan


def summary(record):
    c = record['content']; scan = c.get('scan', {}); tool = scan.get('result', {}).get('tool')
    return dict(provenance=c.get('provenance'), observedAt=c.get('observedAt'),
                source=str(c.get('source', ''))[:1024], scope=str(c.get('scope', ''))[:1024],
                availability=c.get('availability'), binding=scan.get('binding'),
                target={k:scan.get('target',{}).get(k) for k in ('kind','repoRoot','head','branch')},
                tool=tool.get('id') if tool else None,
                complete=scan.get('result', {}).get('complete'),
                currentness='Recorded observation; current content and access are rechecked before effects. Relocation alone does not invalidate identical content.')


def binding_status(d, record):
    from .project_target_binding import snapshot
    c=record.get('content',{});scan=c.get('scan')
    if not scan:return None
    current=snapshot(d);old=scan.get('binding');mode=current['binding']['mode']
    if scan.get('version') not in (1,2,3):reason='SCAN_VERSION_UNSUPPORTED'
    elif mode=='unset':reason='TARGET_ROOT_UNSET'
    elif current.get('confirmationRequired'):reason='LOCATION_TARGET_CONFIRMATION_REQUIRED'
    elif old and any(old.get(k)!=current[k] for k in ('documentId','projectId')):reason='PROJECT_CHANGED'
    else:reason=None
    return dict(recorded=old,current={k:current[k] for k in ('binding','root')},
                matches=reason is None,reason=reason,
                limitation='Binding comparison only; Target bytes and external identity are rechecked before effects.')


def compact(value):
    # Evidence can also be embedded in fixed Plan and approved Design packets.
    # Strip only display copies, never the stored records or decision consumers.
    if isinstance(value, list): return [compact(v) for v in value]
    if not isinstance(value, dict): return value
    if value.get('kind') == 'plan-observation' and isinstance(value.get('content'), dict):
        return {**{k: v for k, v in value.items() if k != 'content'},
                'content': summary(value), 'displaySummary': True, 'readWith': 'plan_resolve'}
    return {k: compact(v) for k, v in value.items()}


def history(d, refs):
    return [dict(ref=r, summary=summary(plan.load(d, r)))
            for r in refs if r['kind'] == 'observation']
