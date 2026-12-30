"""One-way Design/Plan correspondence; semantic fidelity belongs to the reviewer."""
from .plan_governance import digest
from .project_plan_validation import gate


def compare(plan, design, mappings=None):
    covered={x for a in design['actions'] for x in a['planActionIds']}
    detailed={t['testId'] for t in design['verificationDetails']}
    missing=[('action',a['id']) for a in plan['actions'] if a['id'] not in covered]
    missing += [('test',t['id']) for t in plan['tests'] if t['id'] not in detailed]
    return [dict(id=digest([kind,key]),code='REQUIRED_GAP',kind=kind,targetId=key,
        detail='fixed work or verification method missing') for kind,key in missing]


def check_fidelity(request, assessment):
    gate(assessment['fidelity']=='sufficient','/review/fidelity','fidelity','sufficient',
         'DESIGN_MAPPING_REVIEW_REQUIRED','reviewer')
    gate(not request['diagnostics'],'/diagnostics','design-correspondence','fixed work and test methods covered',
         'DESIGN_REPAIR_REQUIRED','author',path_base='request')
