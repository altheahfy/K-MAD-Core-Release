"""Exact product review evidence; route metadata is not identity authentication."""
import base64
import hashlib
from . import draft_store as ds
O2_REVIEW_RULES_V1 = {'kind': 'kmad-o2-definition-review-rules', 'schemaVersion': 1, 'id': 'kmad-o2-definition-review', 'revision': 1, 'rules': [{'id': 'SC-BOUNDARY', 'title': 'Governed target boundary', 'definition': '改訂後のMatrixは、対象製品が実現する能力と利用・運用上のProcessを表すこと。統治・制御の仕組みが存在することを、対象製品の能力が成立したことの代わりにしてはならない。変更する軸・交点・成立条件が対象製品の目的と責任境界に対応することを確認する。'}, {'id': 'SC-PROXY', 'title': 'Capability meaning over repository layout', 'definition': '改訂後のMatrixのCapability・Process・交点と成立条件を、repository、directory、module、fileの配置や存在だけで定義してはならない。実装上の配置は根拠として参照できるが、対象製品の能力・利用過程・成立条件の意味を代替しない。改訂が単なるRepository Mapへの置換になっていないことを確認する。'}]}
RULE_DIGEST = ds.digest(O2_REVIEW_RULES_V1)
LIMIT = 8 * 1024 * 1024


def input_schema():
    from .project_protocol import obj, S, HASH, NUM, enum, items, TEXTS, VERDICT
    from .project_cross_installation import schema
    return obj(dict(kind=dict(const='kmad-definition-review-response'),schemaVersion=dict(const=3),
        requestDigest=HASH,ruleSetDigest=HASH,reviewer=S,contributors=dict(TEXTS,uniqueItems=True),
        ruleResults=items(obj(dict(ruleId=enum('SC-BOUNDARY','SC-PROXY'),result=VERDICT,reason=S)),minItems=2,maxItems=2),
        semanticReview=obj(dict(result=VERDICT,reason=S,mappingDigest=HASH)),
        evidence=items(obj(dict(label=S,sha256=HASH,bytesBase64=dict(type='string',maxLength=LIMIT*2))),maxItems=32),
        findings=items(obj(dict(id=S,severity=enum('material','advisory'),reason=S,affectedRefs=items(S,minItems=1)))),
        resolutions=items(obj(dict(reviewRef=HASH,findingId=S,disposition=enum('resolved','unresolved','not-applicable'),reason=S,evidenceRefs=items(HASH,minItems=1)))),
        supersedes=items(HASH),lineageAssessment=items(obj(dict(relationIndex=NUM,decision=enum('carried','modified','excluded','unknown'),reason=S,evidenceRefs=items(HASH,minItems=1)))),
        independenceDeclaration=obj(dict(reviewerSessionDescription=S,contributedToCurrentProposal=dict(type='boolean'),originalReviewEvidenceRefs=items(HASH),crossInstallationDeclaration=schema()),['reviewerSessionDescription','contributedToCurrentProposal','originalReviewEvidenceRefs'])))

def validate_response(v,request):
    from .project_revision import hexhash, integer
    ds.exact(v,('kind','schemaVersion','requestDigest','ruleSetDigest','reviewer','contributors','ruleResults','semanticReview','evidence','findings','resolutions','supersedes','lineageAssessment','independenceDeclaration'))
    ds.need(v['kind']=='kmad-definition-review-response' and type(v['schemaVersion']) is int and v['schemaVersion']==3)
    ds.need(v['requestDigest']==request['requestDigest'] and v['ruleSetDigest']==RULE_DIGEST==request['ruleSetDigest'],'REVIEW_STALE')
    ds.text(v['reviewer']);ds.need(type(v['contributors']) is list and len(set(v['contributors']))==len(v['contributors']))
    for name in v['contributors']:ds.text(name)
    ds.need(type(v['ruleResults']) is list and len(v['ruleResults'])==2)
    seen=set()
    for r in v['ruleResults']:
        ds.exact(r,('ruleId','result','reason'));ds.text(r['reason']);ds.need(r['result'] in ('PASS','FAIL','REVIEW_REQUIRED'))
        ds.need(r['ruleId'] not in seen);seen.add(r['ruleId'])
    ds.need(seen=={r['id'] for r in O2_REVIEW_RULES_V1['rules']})
    s=v['semanticReview'];ds.exact(s,('result','reason','mappingDigest'));ds.text(s['reason']);ds.need(s['result'] in ('PASS','FAIL','REVIEW_REQUIRED'))
    ds.need(s['mappingDigest']==request['subject']['mappingDigest'],'REVIEW_STALE')
    ds.need(type(v['evidence']) is list and len(v['evidence'])<=32)
    hashes=set();total=0
    for e in v['evidence']:
        ds.exact(e,('label','sha256','bytesBase64'));ds.text(e['label']);hexhash(e['sha256'])
        ds.need(type(e['bytesBase64']) is str and len(e['bytesBase64'])<=LIMIT*2,'SIZE_LIMIT')
        try:raw=base64.b64decode(e['bytesBase64'],validate=True);raw.decode('utf-8')
        except (ValueError,UnicodeError):raise ds.DraftError('INVALID_EVIDENCE') from None
        ds.need(hashlib.sha256(raw).hexdigest()==e['sha256'],'INVALID_EVIDENCE');total+=len(raw);hashes.add(e['sha256'])
    ds.need(total<=LIMIT and len(ds.encode(v))<=16*1024*1024,'SIZE_LIMIT')
    ds.need(type(v['findings']) is list);seen=set()
    for f in v['findings']:
        ds.exact(f,('id','severity','reason','affectedRefs'));ds.text(f['id']);ds.text(f['reason']);ds.need(f['id'] not in seen);seen.add(f['id'])
        ds.need(f['severity'] in ('material','advisory') and type(f['affectedRefs']) is list and bool(f['affectedRefs']))
        for r in f['affectedRefs']:ds.text(r)
    ds.need(type(v['resolutions']) is list and type(v['supersedes']) is list)
    for r in v['supersedes']:hexhash(r)
    seen=set()
    for r in v['resolutions']:
        ds.exact(r,('reviewRef','findingId','disposition','reason','evidenceRefs'));hexhash(r['reviewRef']);ds.text(r['findingId']);ds.text(r['reason'])
        pair=(r['reviewRef'],r['findingId']);ds.need(pair not in seen);seen.add(pair)
        ds.need(r['disposition'] in ('resolved','unresolved','not-applicable'))
        ds.need(type(r['evidenceRefs']) is list and bool(r['evidenceRefs']) and set(r['evidenceRefs'])<=hashes)
    relations=request['subject']['lineage']['relations'];ds.need(type(v['lineageAssessment']) is list and len(v['lineageAssessment'])==len(relations));seen=set()
    for r in v['lineageAssessment']:
        ds.exact(r,('relationIndex','decision','reason','evidenceRefs'));integer(r['relationIndex']);ds.need(r['relationIndex']<len(relations) and r['relationIndex'] not in seen);seen.add(r['relationIndex'])
        ds.need(r['decision'] in ('carried','modified','excluded','unknown'));ds.text(r['reason']);ds.need(type(r['evidenceRefs']) is list and bool(r['evidenceRefs']) and set(r['evidenceRefs'])<=hashes)
    decl=v['independenceDeclaration'];ds.exact(decl,('reviewerSessionDescription','contributedToCurrentProposal','originalReviewEvidenceRefs')+(('crossInstallationDeclaration',) if 'crossInstallationDeclaration' in decl else ()))
    ds.text(decl['reviewerSessionDescription']);ds.need(type(decl['contributedToCurrentProposal']) is bool)
    ds.need(type(decl['originalReviewEvidenceRefs']) is list and set(decl['originalReviewEvidenceRefs'])<=hashes,'INDEPENDENCE_UNVERIFIED')
    return v

def passing(v):return v['semanticReview']['result']=='PASS' and bool(v['semanticReview']['reason'].strip()) and all(r['result']=='PASS' and r['reason'].strip() for r in v['ruleResults'])


def host_lineage(request):
    from .project_lineage import merge,empty,from_route
    result=empty()
    for row in request['subject']['saveProvenance']:result=merge(result,from_route(row['observedRoute']))
    return result


def cross_assessment(request,response,route,clearing=False):
    from .project_cross_installation import assess
    participant=route.get('participant')
    # Native legacy review routes have no authenticated key. Their explicit
    # contributor labels and final native independence confirmation still apply.
    if participant is None:return None
    req=dict(lineage=host_lineage(request),attributionState=dict(issues={}),requestDigest=request['requestDigest'])
    value=dict(lineageAssessment=response['independenceDeclaration'])
    return assess(req,dict(installationId=participant['installationId']),value,
        {participant['installationId']+':'+participant['participantId']},clearing=clearing)

LABEL_NOTICE = 'contributor/reviewerはサービス名・モデル名ではなく実際の会話・担当を識別する自己申告ラベルです（例: Claude Code / session A と Claude Code / session B）。同じラベルは既知寄与との一致として除外しますが、本人同一性を認証した結果ではありません。実際に別の非寄与会話なら対応するラベルを保存・再レビューしてください。寄与した本人の改名では資格は得られません。別ラベル・別接続も独立性の証明ではなく、原応答と実際の非寄与を本人が一回の最終採用時に確認します。'


def clearance(d,p,request,reviews):
    from .project_revision import load_blob
    ds.need(bool(reviews),'REVIEW_REQUIRED')
    # All current and inherited findings remain visible; a later PASS alone cannot erase them.
    known={h:load_blob(d,'evidence',h)['response'] for h in set(p['inheritedReviewRefs'])|set(reviews)}
    candidates=[];exclusions=[]
    for h in reviews:
        v=known[h];validate_response(v,request)
        try:cross_assessment(request,v,load_blob(d,'evidence',h)['observedRoute'],True)
        except ds.DraftError as exc:exclusions.append(exc.code);continue
        if not passing(v):continue
        if any(f['severity']=='material' for f in v['findings']):continue
        if v['independenceDeclaration']['contributedToCurrentProposal']:
            exclusions.append('Reviewer declares contribution to the current proposal');continue
        if v['reviewer'] in set(v['contributors'])|set(p['authors']):
            exclusions.append('Reviewer label matches a contributor label: '+v['reviewer']);continue
        if any(r['decision']=='unknown' for r in v['lineageAssessment']):continue
        # n2: a prior contributor cannot remove their own relevant scope to qualify.
        prior=p['lineage']['predecessorProposalRef']
        if prior and any(r['decision']=='excluded' and p['lineage']['relations'][r['relationIndex']]['relation']!='excluded' for r in v['lineageAssessment']):
            predecessor=load_blob(d,'evidence',prior)
            if v['reviewer'] in predecessor['authors']:continue
        effective=set(p['authors'])
        if prior:
            predecessor=load_blob(d,'evidence',prior)
            related={ref for a in v['lineageAssessment'] if a['decision'] in ('carried','modified') for ref in p['lineage']['relations'][a['relationIndex']]['priorChangeRefs']}
            for prov in predecessor['saveProvenance']:
                if related & set(prov['contributionScope']):effective.add(prov['declaredContributor'])
        if v['reviewer'] in effective:
            exclusions.append('Reviewer label matches a related predecessor contributor label: '+v['reviewer']);continue
        ok=True
        for oldh,old in known.items():
            if oldh==h:continue
            material=[f for f in old['findings'] if f['severity']=='material']
            if not passing(old) and oldh not in v['supersedes']:ok=False
            for f in material:
                resolution=next((r for r in v['resolutions'] if r['reviewRef']==oldh and r['findingId']==f['id']),None)
                if not resolution or resolution['disposition']=='unresolved':ok=False;continue
                if resolution['disposition']=='not-applicable':
                    matching=[i for i,r in enumerate(p['lineage']['relations']) if oldh+':'+f['id'] in r['priorFindingRefs']]
                    if not matching or any(next(a for a in v['lineageAssessment'] if a['relationIndex']==i)['decision']!='excluded' for i in matching):ok=False
        if ok:candidates.append((h,v,sorted(effective)))
    ds.need(bool(candidates),'INDEPENDENCE_OR_REVIEW_UNCLEARED','A noncontributing independent PASS with complete lineage/finding resolution is required. '+ '; '.join(dict.fromkeys(exclusions))+' '+LABEL_NOTICE)
    return candidates[-1]
