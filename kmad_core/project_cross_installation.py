"""Reviewer declaration when installation-local identities cannot prove lineage."""
from . import draft_store as ds
from .plan_governance import digest
from .project_plan_validation import require,gate


def schema():
    from .draft_protocol import obj
    return obj(dict(version=dict(const=1),contribution=dict(enum=['none','contributed','unknown']),
        knownParticipantKeys=dict(type='array',items=dict(type='string'),maxItems=1024),reason=dict(type='string',maxLength=1048576)),
        ['version','contribution','reason'])


def needed(lineage,installation):
    return bool(lineage.get('unknown') or any(k.split(':')[0]!=installation for k in lineage['contributors']))


def instruction(req,installation):
    required=needed(req['lineage'],installation)
    return dict(required=required,assurance='self-declared-cross-installation' if required else 'local-known-lineage',
        message='必要：旧PCを含む当該対象への実質的寄与を申告してください。knownParticipantKeysは分かる場合だけ記入できます。非寄与説明の転記は不要です。' if required else '既知の同一installation来歴を照合します。',
        example=dict(crossInstallationDeclaration=dict(version=1,contribution='none',knownParticipantKeys=[],reason='旧PC側でも当該対象の作成には寄与していません。')) if required else None)


def assess(req,auth,response,identities,clearing=False):
    p='/payload/lineageAssessment/crossInstallationDeclaration';a=response['lineageAssessment'].get('crossInstallationDeclaration')
    required=needed(req['lineage'],auth['installationId']);keys=[]
    if a is not None:
        from .project_protocol import validate_shape
        validate_shape(a,schema());keys=a.get('knownParticipantKeys',[])
        require(len(set(keys))==len(keys),p+'/knownParticipantKeys','unique','unique known keys')
        known=set(req['lineage']['contributors'])|set(identities)
        known.update(x['target'] for x in req.get('attributionState',{}).get('issues',{}).values() if x['target'])
        require(set(keys)<=known,p+'/knownParticipantKeys','known-identity','known Project participant keys')
        gate(not set(keys)&set(req['lineage']['contributors']) or a['contribution']!='none',p,'known-contribution','declaration cannot contradict known contribution','CONTRIBUTOR_REVIEW_DENIED','reviewer')
    confirmed=bool(a and a['contribution']=='none' and a['reason'].strip())
    if clearing:
        gate(not required or confirmed,p,'cross-installation-declaration','explicit non-contribution declaration for old installation lineage','CROSS_INSTALLATION_DECLARATION_REQUIRED','reviewer')
    return dict(required=required,assurance='self-declared-cross-installation' if required and confirmed else 'unconfirmed' if required else 'local-known-lineage',
        declaration=a,requestDigest=req.get('requestDigest'),contributorsDigest=digest(req['lineage']['contributors']),identities=sorted(identities))


def prior_issues(d,*,cache=None):
    """Use saved writer keys and Project-local issues, never today's registry."""
    from . import project_execution as p,project_design as de,project_implementation as im
    from .project_lineage import key
    pc=p.state(d,cache=cache);writers={}
    if pc['fixedRef']:
        fix=p.load(d,pc['fixedRef'],cache=cache)
        writers[key(fix['content']['evaluation']['writer'])]=pc['fixedRef']
    dc=de.state(d,cache=cache)
    if dc['approved']:
        a=de.read(d,dc,dc['approved'],cache=cache)['content']
        writers[key(de.read(d,dc,a['evaluationRef'],cache=cache)['writer'])]=dc['approved']
    ic=im.state(d,cache=cache)
    for pair in ic['decisions'].values():
        a=im.read(d,ic,pair['approvalRef'],cache=cache)['content']
        writers[key(im.read(d,ic,a['evaluationRef'],cache=cache)['writer'])]=pair['approvalRef']
    rows=[]
    for issue_id,issue in pc.get('attributionState',{}).get('issues',{}).items():
        if issue['target'] is None or issue['target'] in writers:
            rows.append(dict(target=dict(kind='attribution',recordRef=issue['origin'],issueId=issue_id),blocking=True,
                reason=issue['reason'],participantKey=issue['target'],savedDecisionRef=writers.get(issue['target'])))
    return rows


def bound_assurance(req,registry,response,writer):
    from .project_attribution import chain
    auth,_=registry.load()
    return dict(assess(req,auth,response,chain(auth,writer,req['lineage']['contributors'])),writer=writer)
