"""Plan v5: one-way work/AC/test relations. Historical graphs are read-only."""
import copy
from . import draft_store as ds
from .plan_governance import digest
from .project_plan_validation import exact, require, reference, STRUCTURE_LIMIT

RULES = ('SC-OUTCOME','SC-BOUNDARY','SC-DIRECTNESS','SC-AUTHORITY','SC-PROXY')
BASE = ('acceptanceCriteria','actions','tests')
# Old collection names belong only to the history reader, never the write schema.
HISTORICAL = ('actors','actions','data','stores','decisions','failures','acceptanceCriteria','tests',
              'sources','obligations','guards','effects','flows','assurances','acceptanceLinks')
QUESTIONS = (
    'Compare original Outcome and ACs with the work: missing needs or unnecessary additions?',
    'Compare responsibilities, authority and data ownership across boundaries.',
    'Inspect necessary order, failure recovery, transfers and human operations.',
    'Trace approved requirements and authority to actual effects and their consumers.',
    'Compare required assurance with actual evidence; inspect counterexamples beyond these relations.')


def prose(value, path):
    require(type(value) is str,path,'type','UTF-8 text')
    try: size=len(value.encode('utf-8'))
    except UnicodeError: require(False,path,'unicode','valid UTF-8')
    require(size<=1024*1024,path,'encodedSize','at most 1 MiB','SIZE_LIMIT')


def identifier(value,path):
    prose(value,path)
    require(bool(value.strip()) and len(value.encode('utf-8'))<=256,path,'identifier','nonempty ID at most 256 UTF-8 bytes')


def array(value,path):
    require(type(value) is list and len(value)<=1024,path,'boundedArray','array of at most 1024 items','SIZE_LIMIT')


def payload_limits(payload):
    """Bound nodes, relation entries and results, including expanded file bodies."""
    total=0
    def walk(value,path,key=''):
        nonlocal total
        if type(value) is list:
            array(value,path);total+=len(value)
            require(total<=4096,path,'aggregateItems','at most 4096 entries in one payload','SIZE_LIMIT')
            for i,item in enumerate(value):walk(item,f'{path}/{i}',key[:-1] if key.endswith('Ids') else key)
        elif type(value) is dict:
            for k,item in value.items():walk(item,path+'/'+k.replace('~','~0').replace('/','~1'),k)
        elif type(value) is str:
            prose(value,path)
            if key=='id' or key.endswith('Id'):identifier(value,path)
    walk(payload,'/payload')


def ids(value,known,path):
    array(value,path)
    require(all(type(x) is str and x in known for x in value),path,'membership','known IDs','DANGLING_STRUCTURE_REF')
    require(len(value)==len(set(value)),path,'unique','distinct IDs')


def action_schema(ref, *, design=False):
    from .draft_protocol import obj
    s=dict(type='string',maxLength=1024*1024); ident=dict(type='string',minLength=1,maxLength=256)
    links=lambda:dict(type='array',items=ident,maxItems=1024,uniqueItems=True)
    fields=dict(id=ident,actor=s,work=s,effect=s,after=links(),inputs=s,authority=s,
        failure=obj(dict(when=s,effect=s,recovery=s)))
    fields['planActionIds' if design else 'acIds']=links()
    if design:fields['sourceRefs']=dict(type='array',items=ref,maxItems=1024,uniqueItems=True)
    return obj(fields,['id','actor','work','effect','planActionIds' if design else 'acIds'])


def input_schema(version, reference, *, design=False):
    from .draft_protocol import obj
    from .project_verification import test_schema
    require(version==5,'/structure/contractVersion','version','5','PLAN_STRUCTURE_UPGRADE_REQUIRED')
    arr=lambda value:dict(type='array',items=value,maxItems=1024)
    return obj(dict(contractVersion=dict(const=5),
        acceptanceCriteria=arr(obj(dict(id=dict(type='string',minLength=1,maxLength=256),text=dict(type='string',maxLength=1024*1024)))),
        actions=arr(action_schema(reference)),tests=arr(test_schema(reference))))


def validate_actions(actions, linked_ids, *, design=False, path='/payload/structure/actions', validate_ref=None):
    array(actions,path); known=set()
    for i,a in enumerate(actions):
        p=f'{path}/{i}'; link='planActionIds' if design else 'acIds'
        exact(a,('id','actor','work','effect',link),p,('after','inputs','authority','failure')+(('sourceRefs',) if design else ()))
        identifier(a['id'],p+'/id');require(a['id'] not in known,p+'/id','unique','distinct action ID');known.add(a['id'])
        for k in ('actor','work','effect','inputs','authority'):
            if k in a:prose(a[k],p+'/'+k)
        ids(a[link],linked_ids,p+'/'+link)
        if 'failure' in a:
            exact(a['failure'],('when','effect','recovery'),p+'/failure')
            for k,v in a['failure'].items():prose(v,p+'/failure/'+k)
        if design and validate_ref:
            array(a.get('sourceRefs',[]),p+'/sourceRefs')
            for j,r in enumerate(a.get('sourceRefs',[])):reference(r,f'{p}/sourceRefs/{j}',validate_ref,'observation')
    edges={a['id']:set(a.get('after',[])) for a in actions}
    for i,a in enumerate(actions):
        ids(a.get('after',[]),known,f'{path}/{i}/after')
        require(a['id'] not in edges[a['id']],f'{path}/{i}/after','acyclic','no self prerequisite')
    # Kahn traversal is bounded and avoids recursion on user supplied graphs.
    remaining=dict(edges)
    while remaining:
        ready={k for k,v in remaining.items() if not v}
        require(bool(ready),path,'acyclic','acyclic mandatory prerequisites')
        remaining={k:v-ready for k,v in remaining.items() if k not in ready}
    return known


def validate(payload, validate_ref, records=None):
    exact(payload,('plan','acceptanceCriteria','testPlan','structure'),'/payload',('sourceRefs','legacyAttribution'))
    for key in ('plan','acceptanceCriteria','testPlan'):prose(payload[key],'/payload/'+key)
    g=payload['structure'];p='/payload/structure'
    exact(g,('contractVersion',*BASE),p)
    require(type(g['contractVersion']) is int and g['contractVersion']==5,p+'/contractVersion','version','5','PLAN_STRUCTURE_UPGRADE_REQUIRED')
    require(len(ds.encode(g))<=STRUCTURE_LIMIT,p,'encodedSize','bounded structure','SIZE_LIMIT')
    for k in BASE:array(g[k],p+'/'+k)
    require(sum(len(g[k]) for k in BASE)<=4096,p,'maxNodes','at most 4096 entries','SIZE_LIMIT')
    ac=set()
    for i,a in enumerate(g['acceptanceCriteria']):
        path=f'{p}/acceptanceCriteria/{i}';exact(a,('id','text'),path)
        identifier(a['id'],path+'/id');prose(a['text'],path+'/text')
        require(a['id'] not in ac,path+'/id','unique','distinct AC ID');ac.add(a['id'])
    actions=validate_actions(g['actions'],ac)
    from .project_verification import normalize_conditions
    conditions=normalize_conditions(g,validate_ref=validate_ref)
    tests={r['testId'] for r in conditions}
    all_ids=[a['id'] for k in BASE for a in g[k]]
    require(len(all_ids)==len(set(all_ids)),p,'unique','globally distinct IDs')
    refs=payload.get('sourceRefs',[]);array(refs,'/payload/sourceRefs')
    for i,r in enumerate(refs):
        reference(r,f'/payload/sourceRefs/{i}',validate_ref)
        require(r['kind'] in ('proposal','observation'),f'/payload/sourceRefs/{i}/kind','kind','proposal or observation')
        if records is not None:require(r in records[r['kind']],f'/payload/sourceRefs/{i}','membership','record in this Project')
    unresolved=[]
    if not ac:unresolved.append(p+'/acceptanceCriteria')
    for i,a in enumerate(g['acceptanceCriteria']):
        if not any(a['id'] in x['acIds'] for x in g['actions']) or not any(a['id'] in t['acIds'] for t in g['tests']):
            unresolved.append(f'{p}/acceptanceCriteria/{i}')
    for i,t in enumerate(g['tests']):
        if not t['actionIds'] or t['applicability']['kind']=='unknown':unresolved.append(f'{p}/tests/{i}')
    relations=[dict(acId=a['id'],actionIds=[x['id'] for x in g['actions'] if a['id'] in x['acIds']],
                     testIds=[t['id'] for t in g['tests'] if a['id'] in t['acIds']]) for a in g['acceptanceCriteria']]
    return dict(coverage=(ac,tests,actions),structureContractVersion=5,structureDigest=digest(g),
        relations=relations,unresolved=unresolved,structuralReady=not unresolved,
        ruleViews=[dict(ruleId=r,questions=[q,'Inspect original materials and independent counterexamples.']) for r,q in zip(RULES,QUESTIONS)],
        verificationConditions=conditions)


def legacy_view(payload, ref):
    g=payload.get('structure',{})
    return dict(historical=True,currentUsable=False,migrationRequired=True,
        structureContractVersion=g.get('contractVersion',1),structuralReady=False,
        comparisonReadiness='historical',sourceRef=ref,method='original-record-fields',
        knownRelations=copy.deepcopy(g.get('acceptanceLinks',[])))
