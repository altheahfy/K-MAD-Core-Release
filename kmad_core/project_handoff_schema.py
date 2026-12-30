"""Closed HANDOFF tool vocabulary; runtime validators live with its owner."""
from .draft_protocol import obj, UUID, nullable

# The owner bounds encoded payload bytes. Draft's 4000-character text schema
# would silently prevent HANDOFF's approved embedded documents on SDK entry.
S = dict(type='string')

KEY = dict(type='string', pattern='^(0|[1-9][0-9]*)$', maxLength=100)
REF = obj(dict(sharingId=UUID, taskId=UUID, creationKey=KEY, eventId=UUID,
               revision=dict(type='integer', minimum=1, maximum=4096),
               sha256=dict(type='string', pattern='^[0-9a-f]{64}$')))
STATUS = dict(enum=['READY', 'CLAIMED', 'COMPLETE', 'BLOCKED', 'ACKNOWLEDGED'])
FILTER = obj(dict(toParticipantId=UUID, status=STATUS), [])
CURSOR = dict(oneOf=[
    obj(dict(sharingId=UUID, filter=FILTER, order=dict(const='desc'), beforeKey=KEY, lowerKey=KEY, upperKey=KEY)),
    obj(dict(sharingId=UUID, filter=FILTER, order=dict(const='asc'), afterKey=KEY, upperKey=KEY))])
PAYLOAD = obj(dict(title=dict(type='string', minLength=1, maxLength=200), body=S, outcomeRef=nullable(S),
    artifactRefs=dict(type='array', maxItems=32, items=obj(dict(label=S,
        uri=dict(type='string', maxLength=2048, pattern='^(https://|kmad-handoff:)')))),
    documents=dict(type='array', maxItems=8, items=obj(dict(name=S,
        mediaType=dict(enum=['text/plain', 'text/markdown', 'application/json']), text=S)))))


def inputs(expected):
    return {
        'handoff_list': obj(dict(expected=expected, filter=FILTER, order=dict(enum=['desc', 'asc']),
            cursor=nullable(CURSOR), afterKey=KEY, limit=dict(type='integer', minimum=1, maximum=50),
            participantAfterId=UUID,sharingId=UUID), ['expected']),
        'handoff_read': obj(dict(expected=expected, taskId=UUID,sharingId=UUID, selector=dict(oneOf=[
            obj(dict(kind=dict(const='head'))), obj(dict(kind=dict(const='event'), eventRef=REF)),
            obj(dict(kind=dict(const='operation'), operationId=UUID))])),['expected','taskId','selector']),
        'handoff_publish': obj(dict(expected=expected, taskId=UUID, operationId=UUID,
            expectedParent=nullable(REF), status=STATUS,
            type=dict(enum=['information', 'request', 'instruction', 'result', 'decision']),
            payload=PAYLOAD, toParticipantId=UUID),
            ['expected', 'taskId', 'operationId', 'expectedParent', 'status', 'type', 'payload']),
    }
