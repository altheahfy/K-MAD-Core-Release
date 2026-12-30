from . import project_verification as verification
"""Incremental, Project-local attribution for v3 PLAN requests."""
from . import draft_store as ds
from .plan_governance import digest
from .project_plan_validation import diagnosed


def empty():
    return dict(version=1, issues={}, historicalUnknown=[])


def validate(state, validate_ref):
    ds.exact(state, ('version','issues','historicalUnknown'))
    ds.version(state['version'])
    ds.need(type(state['issues']) is dict and type(state['historicalUnknown']) is list)
    for ref in state['historicalUnknown']:
        validate_ref(ref)
        ds.need(ref['kind']=='evaluation')
    for key, issue in state['issues'].items():
        ds.exact(issue, ('origin','kind','index','target','reason','candidate'))
        validate_ref(issue['origin'])
        ds.integer(issue['index'],0)
        ds.need(issue['kind'] in ('unconfirmed','mapping','reviewer','legacy-format'))
        ds.need(key==digest([issue['origin'],issue['kind'],issue['index']]))
        ds.text(issue['reason'])
        if issue['target'] is not None:
            ds.need(type(issue['target']) is str and issue['target'].count(':')==1)
            for part in issue['target'].split(':'):
                ds.uid(part)
        if issue['candidate'] is not None:
            c=issue['candidate']
            ds.exact(c,('proposal','mapping','evidenceRefs','reason','outcomeDigest'))
            validate_ref(c['proposal'])
            ds.need(c['proposal']['kind']=='proposal')
            ds.exact(c['mapping'],('participantId','authorizationRevision','sourceRefs'))
            ds.uid(c['mapping']['participantId'])
            ds.integer(c['mapping']['authorizationRevision'])
            nonempty_list(c['mapping']['sourceRefs'])
            for s in c['mapping']['sourceRefs']: ds.text(s)
            nonempty_list(c['evidenceRefs'])
            for e in c['evidenceRefs']:
                validate_ref(e)
                ds.need(e['kind']=='observation')
            ds.text(c['reason'])
            ds.text(c['outcomeDigest'])


def add_issue(state, origin, kind, index, target, reason):
    key = digest([origin, kind, index])
    state['issues'].setdefault(key, dict(origin=origin, kind=kind, index=index,
                                         target=target, reason=reason, candidate=None))
    return key


@diagnosed('/lineage','independent-chain','known replacement chain with no substantive contributor','reviewer',path_base='request')
def chain(auth, writer, contributors):
    ds.need(writer['installationId'] == auth['installationId'], 'INDEPENDENCE_UNKNOWN')
    result = set()
    pid = writer['participantId']
    while pid is not None:
        key = auth['installationId'] + ':' + pid
        ds.need(key not in result and pid in auth['participants'], 'INDEPENDENCE_UNKNOWN')
        ds.need(key not in contributors, 'CONTRIBUTOR_REVIEW_DENIED')
        result.add(key)
        pid = auth['participants'][pid]['replaces']
    return result


def applicable(state, identities):
    return {key for key, issue in state['issues'].items()
            if issue['target'] is None or issue['target'] in identities}


def nonempty_list(value):
    ds.need(type(value) is list and bool(value))


def native_match(auth, mapping, *, historical=False):
    participant = auth['participants'].get(mapping['participantId'])
    return bool(participant and (historical or participant['authorizationRevision'] == mapping['authorizationRevision'])
                and all(s in participant['sourceRefs'] for s in mapping['sourceRefs']))


def apply_proposal(control, ref, record, auth):
    payload = record['content']['payload']
    att = payload.get('legacyAttribution')
    if att is None:
        return
    ds.need(type(att) is dict)
    ds.need(record['writer']['installationId']==auth['installationId'],'ATTRIBUTION_STALE')
    ds.exact(att, ('outcomeDigest','participants','evidenceRefs','reason','unconfirmed') +
             (('resolutions',) if 'resolutions' in att else ()))
    ds.need(att['outcomeDigest'] == record['subject']['contentDigest'], 'ATTRIBUTION_STALE')
    ds.text(att['reason'])
    nonempty_list(att['participants'])
    nonempty_list(att['evidenceRefs'])
    ds.need(all(e in [u['ref'] for u in verification.collect_refs(payload,'plan-review')] for e in att['evidenceRefs']), 'ATTRIBUTION_UNCONFIRMED')
    state = control['attributionState']
    matched = {}
    for i, m in enumerate(att['participants']):
        ds.exact(m, ('participantId','authorizationRevision','sourceRefs'))
        pid = m['participantId']
        ds.uid(pid)
        ds.integer(m['authorizationRevision'])
        nonempty_list(m['sourceRefs'])
        for source in m['sourceRefs']:
            ds.text(source)
        key = auth['installationId'] + ':' + pid
        if native_match(auth,m,historical=True):
            ds.need(native_match(auth,m),'ATTRIBUTION_STALE')
        if native_match(auth,m):
            matched[pid] = m
            known = control['lineage']['contributors']
            if key not in known:
                known.append(key)
                known.sort()
        else:
            target = key if pid in auth['participants'] else None
            add_issue(state,ref,'mapping',i,target,'原会話と参加者の登録が一致しません')
    ds.need(type(att['unconfirmed']) is list)
    for i, reason in enumerate(att['unconfirmed']):
        ds.text(reason)
        add_issue(state,ref,'unconfirmed',i,None,reason)
    resolutions = att.get('resolutions', [])
    ds.need(type(resolutions) is list)
    seen = set()
    for r in resolutions:
        ds.exact(r,('issueRef','participantId','sourceRefs','reason'))
        ds.text(r['reason'])
        ds.uid(r['participantId'])
        k = r['issueRef']
        ds.need(type(k) is str and k not in seen and k in state['issues'],'ATTRIBUTION_UNCONFIRMED')
        seen.add(k)
        m = matched.get(r['participantId'])
        issue = state['issues'][k]
        ds.need(m and r['sourceRefs']==m['sourceRefs'] and not att['unconfirmed'],'ATTRIBUTION_UNCONFIRMED')
        ds.need(issue['target'] in (None,auth['installationId']+':'+m['participantId']), 'ATTRIBUTION_UNCONFIRMED')
        # The Operator associates this specific issue with the original source in the native record.
        ds.need('issue:'+k in m['sourceRefs'] and any(not s.startswith('issue:') for s in m['sourceRefs']),
                'ATTRIBUTION_UNCONFIRMED')
        issue['candidate'] = dict(proposal=ref,mapping=m,evidenceRefs=att['evidenceRefs'],reason=r['reason'],
                                  outcomeDigest=att['outcomeDigest'])


def migrate_proposal(control, ref, record, auth):
    """Only the optional historical payload was opaque. Blob identity and digest are mandatory."""
    payload = record['content']['payload']
    if 'legacyAttribution' not in payload:
        return
    att = payload['legacyAttribution']
    state = control['attributionState']
    def unidentified(index):
        field='legacyAttribution' if index==0 else f'legacyAttribution.participants[{index-1}]'
        add_issue(state, ref, 'legacy-format', index, None, f'旧形式の帰属対応を検証できません（{field}）。')

    if not isinstance(att, dict):
        unidentified(0)
        return
    # A malformed sibling must neither authenticate a writer nor hide a recognizable concern.
    unknowns = att.get('unconfirmed')
    if isinstance(unknowns, list):
        for i, reason in enumerate(unknowns):
            try:
                ds.text(reason)
            except ds.DraftError:
                unidentified(0)
            else:
                add_issue(state, ref, 'unconfirmed', i, None, reason)
    else:
        unidentified(0)
    try:
        ds.exact(att, ('outcomeDigest','participants','evidenceRefs','reason','unconfirmed'))
        ds.text(att['reason'])
        ds.need(att['outcomeDigest']==record['subject']['contentDigest'])
        nonempty_list(att['participants'])
        nonempty_list(att['evidenceRefs'])
        ds.need(all(e in payload['evidenceRefs'] for e in att['evidenceRefs']))
        ds.need(record['writer']['installationId']==auth['installationId'])
    except ds.DraftError:
        unidentified(0)
        return
    for i, mapping in enumerate(att['participants']):
        try:
            ds.exact(mapping, ('participantId','authorizationRevision','sourceRefs'))
            ds.uid(mapping['participantId'])
            ds.integer(mapping['authorizationRevision'])
            nonempty_list(mapping['sourceRefs'])
            for source in mapping['sourceRefs']:
                ds.text(source)
        except ds.DraftError:
            unidentified(i+1)
            continue
        pid=mapping['participantId']
        key=auth['installationId']+':'+pid
        if native_match(auth,mapping,historical=True):
            known=control['lineage']['contributors']
            if key not in known:
                known.append(key)
                known.sort()
        else:
            add_issue(state,ref,'mapping',i,key if pid in auth['participants'] else None,
                      '旧資料の原会話と参加者の登録が一致しません')


def migrate(control, load, auth):
    """Called only inside a save/import transaction. Never rescan on view or FIX."""
    control['attributionState'] = state = empty()
    refs = control['records']
    if sum(len(refs[k]) for k in ('proposal','evaluation','fix'))>2048:
        raise ds.DraftError('MIGRATION_LIMIT','移行対象の件数上限（records.proposal/evaluation/fix、合計2048件）を超えました')
    size = 0
    for kind in ('proposal','evaluation','fix'):
        for ref in refs[kind]:
            location=f"{kind} {ref['id']} rev{ref['revision']} digest={ref['digest']}"
            try:
                record = load(ref)
            except (ds.DraftError,OSError) as exc:
                raise ds.DraftError(getattr(exc,'code','HISTORY_UNAVAILABLE'),
                                    f'移行元の記録を読み取れません（records.{kind}: {location}）') from exc
            size += len(ds.encode(record))
            if size > 64*1024*1024:
                raise ds.DraftError('MIGRATION_LIMIT',f'移行の容量上限を超えました（records.{kind}: {location}）')
            if kind=='proposal':
                migrate_proposal(control,ref,record,auth)
            elif kind=='evaluation' and record['content'].get('lineageAssessment',{}).get('conclusion')=='unknown':
                state['historicalUnknown'].append(ref)
            elif kind=='fix':
                req = record['content']['request']
                att = req.get('legacyAttribution')
                if att and req['lineage']['unknown']:
                    known=set(control['lineage']['contributors'])
                    installation=record['content']['evaluation']['writer']['installationId']
                    known.update(installation+':'+m['participantId'] for m in att['participants'])
                    control['lineage']['contributors']=sorted(known)


@diagnosed('/lineageAssessment','lineage-assessment','current applicable resolutions with valid attribution and evidence','reviewer')
def assess_independence(req, identities, auth, response, *, clearing):
    state=req['attributionState']
    relevant=applicable(state,identities)
    a=response['lineageAssessment']
    ds.need(type(a) is dict)
    ds.exact(a,('conclusion','reason')+(('acceptedResolutions',) if 'acceptedResolutions' in a else ())+(('crossInstallationDeclaration',) if 'crossInstallationDeclaration' in a else ()))
    from .project_cross_installation import assess
    assess(req,auth,response,identities,clearing=clearing)
    verification.text(a['reason'],'/payload/lineageAssessment/reason')
    ds.need(a['conclusion'] in ('sufficient','unknown'))
    accepted=a.get('acceptedResolutions',[])
    ds.need(type(accepted) is list and all(type(k) is str for k in accepted))
    ds.need(len(set(accepted))==len(accepted) and set(accepted)<=relevant,'ATTRIBUTION_UNCONFIRMED')
    for k in accepted:
        c=state['issues'][k]['candidate']
        ds.need(c and c['outcomeDigest']==req['material']['subject']['contentDigest']
                and native_match(auth,c['mapping']) and all(e in [u['ref'] for u in verification.collect_refs(req['material']['content']['payload'],'plan-review')] for e in c['evidenceRefs']), 'ATTRIBUTION_UNCONFIRMED')
    if clearing:
        from .project_plan_validation import gate
        gate(a['conclusion']=='sufficient' and bool(a['reason'].strip()) and relevant==set(accepted),'/lineageAssessment','independence-resolved','sufficient assessment with all applicable resolutions','INDEPENDENCE_UNKNOWN','reviewer')
    return relevant
