"""Offline question authoring and integrity audit. Never ingests or runs retrieval.

Run from backend with PYTHONPATH=.: python evaluation/datasets/enterprise_v1/authoring/build_questions.py
The corpus draft and its generator remain untouched; output is evaluation_manifest.json.
"""
from collections import Counter, defaultdict
from difflib import SequenceMatcher
import json
from pathlib import Path
import re
import random

from app.services.benchmark_dataset import DatasetManifest, SourcePassageAnnotation, dataset_fingerprint, load_dataset

ROOT = Path(__file__).resolve().parents[1]
PREVIOUS = 'e9a0ec9e94612b0c688442940644c97b98ccdb1c45f00741bee1f2a11250ec44'
ALLOWED = {'employee': {'COMPANY'}, 'hr': {'COMPANY', 'HR_ONLY'},
           'admin': {'COMPANY', 'HR_ONLY', 'PRIVATE'}}

# Hand-authored questions, selected before any retrieval experiment.
# Each row contains essential original source IDs, then the question.
DIRECT = '''
handbook-s01|Who should receive a conduct complaint, and how soon must I send it?
leave-s01|What annual leave allowance applies to a full-time employee under the current policy?
attendance-s01|During which hours should colleagues be available to collaborate?
compensation-s02|Whose approval is needed before changing an employee's salary?
performance-s01|How far back should I look for evidence when preparing calibration?
onboarding-s01|What has to happen before a new hire's account is activated?
architecture-s03|Which system holds the authoritative accepted device registrations?
api-s04|What does the API return when a device registration succeeds?
incident-s02|How quickly must we assign an incident commander?
deployment-s02|How many reviewers must approve a change to device registration?
catalog-s03|Who owns the telemetry queue, and what is its catalog identifier?
troubleshooting-s06|What should an operator capture before rotating a failing instance?
expenses-s01|How long after a purchase can I submit the expense claim?
travel-s02|Which rail class should I book, and is there an accessibility exception?
procurement-s05|What must receiving staff confirm before an invoice is authorized?
vendors-s03|How often do we reassess high-risk suppliers?
budgets-s04|Which two spending states must a forecast distinguish?
access-s06|How frequently are access reviews scheduled?
security-response-s04|What records must accompany copies of incident evidence?
classification-s06|What needs to be recorded when a document's classification changes?
credentials-s02|Where should service credentials be stored?
compliance-s06|What verification information must remain after an assurance finding is closed?
facilities-s02|What arrangements are required for an office visitor?
remote-s01|What must be agreed before I work remotely on a regular basis?
continuity-s04|Who records the decisions made during recovery?
support-s03|Which desk can help with a rejected expense claim?
strategy-s03|What two elements belong in an investment proposal?
organization-s02|Who do Edge Systems and Data Systems report to?
quarterly-s02|How often did telemetry delay exceed twelve minutes in Q1 2028?
restructuring-s03|What review must happen before discussing individual role changes under Cedar?
'''

SEMANTIC = '''
handbook-s06|My manager is involved in the retaliation concern. Do I still have to report through them?
leave-s06|I'm still on probation. Does that stop me building up leave each month?
attendance-s04|Should time spent responding while on call be folded into my ordinary office attendance?
compensation-s04|As a manager seeking pay guidance, am I supposed to receive my colleagues' individual salaries?
performance-s03|Can time away on protected leave count against someone's impact assessment?
onboarding-s04|Will a starter account automatically let a new colleague into production?
architecture-s05|How can we follow the same request as it travels between services?
api-s06|Is one confirmation enough to remove a device registration?
incident-s04|We want to replay queued events. What needs to finish first?
deployment-s06|How should a schema rollout be staged so the database changes follow the documented sequence?
catalog-s06|Is naming just a primary owner enough for a service catalog entry?
troubleshooting-s04|An inventory lookup missed the cache. What should we try before escalating?
expenses-s03|Can I reclaim the wine portion if it appears on the same receipt as dinner?
travel-s06|I'm adding a weekend to a work trip. How should I separate the booking costs?
procurement-s04|Can I divide a purchase into smaller orders to stay below the approval limit?
vendors-s06|Before removing a supplier, how do we establish that it no longer holds our restricted information?
budgets-s05|If People has training money left over, does Engineering automatically get to use it?
access-s04|I own the document. Does that let me bypass the role restrictions on reading it?
security-response-s06|What confirmation is needed before we close containment involving revoked access?
classification-s05|If I combine differently classified material into a summary, which classification follows the summary?
credentials-s03|Should an operational guide include the password itself or a pointer to it?
compliance-s04|A preservation request names some records due for deletion. Should routine deletion continue?
facilities-s05|Can a delivery team temporarily leave equipment across an emergency exit?
remote-s03|Does a broken laptop at home need a separate remote-only support route?
continuity-s06|A recovered service is responding again. What checks are still required before treating it as restored?
support-s01|Where can I ask whether I qualify for leave or get help with joining the company?
strategy-s06|Does mentioning a possible acquisition mean teams can treat it as an approved commitment?
organization-s06|What should a department head arrange so decisions can continue during their absence?
quarterly-s06|Are the reported revenue numbers final before Finance has closed the quarter?
restructuring-s06|If the organizational transition happens, what incident-command arrangement is intended to continue?
'''

EXACT = '''
catalog-s01|I found LUM-17 in a ticket. Which service and owner does it identify?
catalog-s02|Does LUM-71 refer to device telemetry or learning uploads, and who owns it?
catalog-s04|Resolve ATLAS-02 to its service name and responsible team.
catalog-s05|Who is the current owner of REEF-08, and what does that service do?
troubleshooting-s01|Our device returned LUM-E17. What does that code indicate?
troubleshooting-s02|Someone reported LUM-E71 after uploading a learning file. What does it mean?
api-s02|What condition is identified by REG-409?
api-s03|What limit has a caller exceeded when REG-429 appears?
api-s01|Which client identifier requirement applies to POST /v2/devices?
support-s06|How do SUP-17 and SUP-71 differ?
incident-s01|Which failure meets the documented SEV-1 definition?
catalog-s06|Under CAT-201, what extra owner must an entry name?
deployment-s05|For an emergency release under ENG-204, what reference and follow-up are required?
security-response-s02|When there is a service outage without suspected compromise, which policy reference governs it?
performance-s04|What is the 2028 deadline for managers to submit calibration packets?
restructuring-s04|On what date is the Cedar implementation decision scheduled?
architecture-s02|What retention rule applies to unacknowledged events in Tern Queue?
architecture-s04|What maximum staleness is permitted for inventory served by Reef Cache?
continuity-s01|What is the documented RTO for customer registration?
continuity-s02|What is the telemetry RPO?
access-s05|How long does a temporary privileged access grant last?
credentials-s05|How many authorized administrators must approve recovery?
procurement-s03|What review is required for software that handles HR_ONLY material?
compliance-s02|Which details must an audit evidence export request identify?
facilities-s01|What are the weekday opening hours for North Quay?
'''

MULTI = '''
security-response-s01 credentials-s04|A service credential may have leaked. Who must be told, and what action is required for the credential?
incident-s01 support-s02|Telemetry ingestion has failed completely in Lumen. What severity applies, and which support team handles the failure?
incident-s03 catalog-s01|Before restarting Tern consumers, which service must we check and which team owns it?
incident-s04 architecture-s03|We are preparing queue replay. Which reconciliation must finish, and which system is authoritative for registrations?
troubleshooting-s01 support-s02|A Lumen device reports LUM-E17. What does it indicate, and which operational support team handles Lumen failures?
troubleshooting-s04 catalog-s04|A cache miss needs its documented retry. Which system should receive it and who owns that system?
deployment-s03 incident-s05|During a SEV-1 recovery using a canary release, what initial traffic and duration apply, and how often are customers updated?
continuity-s01 architecture-s03|For registration recovery planning, what is the time objective and which store is authoritative for accepted registrations?
continuity-s02 architecture-s02|When assessing telemetry recovery, distinguish the recovery point objective from the queue's unacknowledged-event retention period.
remote-s02 credentials-s02|While working on public Wi-Fi, how should I connect and where should service credentials remain?
remote-s02 credentials-s06|At a shared workspace on public Wi-Fi, may we share a staff login, and what connection protection is required?
handbook-s05 remote-s06|How soon are workplace adjustments reviewed, and can they change the usual onsite planning frequency?
leave-s04 support-s01|I need emergency care leave. When can I notify the company, and where can I ask about eligibility?
attendance-s05 remote-s01|A field technician works remotely and cannot attend a live handover. What alternative handover is allowed, and what remote arrangement must already be agreed?
onboarding-s03 classification-s02|For onboarding classification training, when is it due and which roles may read HR_ONLY material?
onboarding-s04 access-s05|Explain why a starter bundle and an eight-hour privileged grant should not be treated as the same production-access entitlement.
performance-s03 leave-s06|An employee is on probation and protected leave. What do the policies say about monthly accrual and impact ratings?
compensation-s02 organization-s05|A salary change needs employee-policy interpretation. Who owns that interpretation, and whose approval is required for the salary change?
expenses-s02 travel-s01|For a domestic hotel costing 130 credits per night, what nightly cap applies and is an itemized receipt required?
expenses-s03 travel-s03|While checking a travel-day meal claim that includes wine, what daily cap and alcohol exclusion must I apply?
procurement-s03 vendors-s02|We are buying payroll software that handles HR_ONLY data. What classification review and vendor checks are required?
vendors-s06 classification-s05|When ending a supplier relationship involving summaries of restricted data, what evidence is needed and how should those summaries be classified?
compliance-s03 access-s06|How often do the access controls schedule reviews, and what record does the evidence policy require for quarterly reviews?
strategy-s02 quarterly-s01|Can the reported Q1 registration availability alone establish the three-month stability condition for a regional launch? State the reported figure and the condition.
organization-s03 restructuring-s06|How does Cedar's incident-command contingency relate to the team currently responsible for coordination across engineering services?
'''

# Third field supplies the evaluated numerical conclusion; source facts remain verbatim.
NUMERICAL = '''
leave-s01 leave-s02|Assuming a full-year entitlement, how many annual leave days correspond to a 20-hour contract against the 40-hour standard?|11 days: 22 * 20 / 40. No unstated partial-year adjustment; exact value.
leave-s05|I have eight unused leave days. What is the maximum number I may carry into the next leave year?|At most 5 days; the corpus does not authorize carrying all 8.
leave-s03|I want six consecutive days off. How much advance notice does the policy require?|10 business days; six exceeds the five-day threshold.
attendance-s06|What count and time window trigger a review of repeated lateness?|3 events in 30 days; preserve both units.
compensation-s01|What is the width of the Band C engineering annual pay range?|22000 credits per year, calculated as 84000 - 62000; exact.
compensation-s03|An off-cycle salary adjustment is nine percent. Does it cross the executive-approval threshold?|Yes; 9% exceeds 8%, so executive approval is required.
compensation-s06|What is the default lifetime of a temporary duty allowance without renewal?|90 days.
performance-s05|How long does an employee have to appeal a calibration outcome?|10 business days.
onboarding-s02|How far before a new hire arrives should the standard laptop be requested?|5 business days.
api-s05|What is the maximum number of device records on one API results page?|100 records per page.
troubleshooting-s05|Would 95 seconds of clock skew cross the documented registration-blocking limit?|Yes; 95 seconds exceeds 90 seconds.
expenses-s04 expenses-s05|Using the expense approval decision table, who handles a 500-credit claim and who handles a 501-credit claim?|500: manager approval; 501: Finance review. The threshold is strictly above 500 for Finance.
expenses-s06|Can a third lost-receipt claim in the same quarter use the declaration allowance?|No; the limit is 2 claims per quarter.
travel-s01|What is the lodging cap for three domestic nights if each night qualifies and there are no other charges?|420 credits, 3 * 140; exact upper bound, not automatic reimbursement.
travel-s03|For two qualifying travel days, what is the combined meal reimbursement cap?|90 credits, 2 * 45; exact upper bound, not approval of every meal item.
travel-s04|Does an eight-night trip need department-head approval under the duration rule?|Yes; 8 nights exceeds 7 nights.
procurement-s01 procurement-s02|For a 16000-credit order, which quotation and board-review thresholds are crossed?|Both: 2 comparable quotations above 3000 credits and procurement review board above 15000 credits.
budgets-s01 budgets-s02|What is the combined Q2 2028 training allocation for Engineering and People?|60000 credits: 48000 + 12000; exact, without implying funds are transferable.
quarterly-s01 quarterly-s05|How many percentage points separate Q1 registration availability and the Q2 target?|0.04 percentage points: 99.95 - 99.91; accept 4 basis points, not 0.04 percent relative growth.
facilities-s06|How long can a reserved meeting room remain unattended before its reservation expires?|15 minutes.
'''

# These are distinct precedence/clarification situations, not invented contradictions.
CONFLICT = '''
deployment-s01 security-response-s03|A security containment change is needed on Friday. Must it wait for the normal production window?|Security containment takes priority over the Tuesday-to-Thursday routine window; do not infer that all other approval controls are waived.
catalog-s05 restructuring-s01 restructuring-s02|Cedar mentions Data Systems, but the catalog lists Edge Systems for Reef. Which owner should I use now?|Edge Systems remains current. The July 1 move to Data Systems is a proposal and Cedar is unapproved.
remote-s05 remote-s06|A standard onsite planning request clashes with an accessibility adjustment. Is the standard frequency absolute?|No; accessibility adjustments can override the standard frequency. Do not invent the individual's accommodation.
compliance-s01 compliance-s04|A named audit record reaches its normal retention limit while a legal preservation request is active. Should it be routinely deleted?|No; the preservation request suspends routine deletion for named records despite the ordinary eighteen-month retention rule.
'''

AMBIGUOUS = '''
leave-s02|I'm part time. How much annual leave do I get?|Ask for contracted weekly hours and applicable full-year entitlement; explain prorating by hours divided by 40 without inventing a personal balance.
leave-s03 leave-s04|I need several days away with very little notice. Is my notice acceptable?|Clarify duration and whether emergency care leave applies; distinguish the over-five-day rule from next-business-day emergency notice.
attendance-s05|Can I skip the live handover?|Clarify whether the person is a field technician and whether a recorded asynchronous handover is arranged; no blanket waiver.
compensation-s03|Does my off-cycle pay adjustment need executive sign-off?|Ask for the percentage; the rule applies above eight percent, not every adjustment.
performance-s06|Am I ready for promotion based on a strong project?|Clarify sustained scope across two review cycles; a single project alone does not establish the required evidence.
expenses-s02|Do I need an itemized receipt for this purchase?|Ask for the amount; the stated rule applies above 120 credits, without inventing requirements below the threshold.
expenses-s04 expenses-s05|Who can approve my expense claim?|Ask for the amount; distinguish up to 500 credits from above 500.
travel-s02|Can I book something other than standard rail class?|Clarify whether accessibility requires the exception; do not assume preference is enough.
travel-s04 travel-s05|Can the trip be approved after I've already left?|Clarify whether this is emergency incident travel and elapsed time; distinguish the within-two-day exception from the duration approval rule.
procurement-s01 procurement-s02|Do we need quotations or a board review for this order?|Ask for order value; explain the above-3000 and above-15000 thresholds without approving an unspecified purchase.
vendors-s04|Our supplier changed ownership. When is reassessment due?|Clarify whether the ownership change is material; the thirty-day rule is conditional on materiality.
access-s01 access-s02 access-s03|Can my colleague open this document?|Ask for the colleague's role and document classification; do not infer access from the questioner's own role.
classification-s05|What label should go on a summary combining several documents?|Ask for every contributing classification; use the most restrictive, rather than choosing a label without inputs.
troubleshooting-s03|The queue seems slow. Do I need to inspect consumer health now?|Ask for measured lag; inspection is triggered above twelve minutes.
deployment-s04|Registration errors went up. Should I roll back now?|Ask for error percentage and sustained duration; the stated trigger is above two percent for five minutes.
continuity-s05|Should we activate the alternate workspace today?|Ask for the office-closure forecast; the documented activation condition is a four-hour forecast.
'''

ABSENT = '''
What is my remaining annual leave balance after my holiday last month?
Which named person is the People duty officer today?
What is the street address of the North Quay office?
What telephone number reaches Platform Duty overnight?
Which production URL should I send a device registration request to?
What is the current live queue depth for Tern?
How many employees currently work in Edge Systems?
What exchange rate should convert credits to euros for this week's claim?
Which hotel has an approved corporate rate in North Quay?
What exact password manager product is the approved secret store?
Which individual is assigned incident command for today's outage?
What was the resolution time of yesterday's Lumen incident?
How many days of bereavement leave does the company provide?
What mileage rate applies if I drive my own car on business?
What home internet allowance can I claim each month?
Which countries are approved for cross-border remote work?
How many salary payments will I receive in a year?
What interest rate applies to a late supplier invoice?
What is the production database connection string for Atlas?
Which customer contract has the strictest telemetry service credit clause?
What exact dollar amount did the latest acquisition cost?
Which named supplier failed its last security reassessment?
What rating did my manager give me in the latest calibration?
How many registration requests were processed in Q1 2028?
At what time today will the office water leak be repaired?
'''

# Five families of role variants: 15 questions, plus ten below.
PERMISSION_FAMILIES = [
    ('compensation-s01', 'What annual range applies to Band C engineering pay?'),
    ('budgets-s01', 'How much is allocated to Engineering training in Q2 2028?'),
    ('onboarding-s02', 'When should a manager request a new starter laptop?'),
    ('quarterly-s03', 'What fictional revenue was recognized in Q1 2028?'),
    ('restructuring-s04', 'When is the Cedar implementation decision scheduled?'),
]


def main():
    draft = load_dataset(ROOT / 'manifest.json')
    assert draft.fingerprint == PREVIOUS
    sources = {s.source_id: s for s in draft.sources}
    docs = {d.document_id: d for d in draft.documents}
    bodies = {d.document_id: (ROOT / d.path).read_text(encoding='utf-8') for d in draft.documents}
    annotations = list(draft.sources)
    table = SourcePassageAnnotation(
        source_id='expenses-table', document_id='expenses', document_version='2',
        text=bodies['expenses'][bodies['expenses'].index('Expense decision table'):].strip(),
        location={'heading': 'Expense decision table'}, provenance='synthetic')
    annotations.append(table)
    sources[table.source_id] = table
    table_rows = {
        'expenses-s02': 'Purchase above 120 credits | Attach itemized receipt | Claimant',
        'expenses-s03': 'Alcohol on a meal receipt | Exclude alcohol amount | Claimant',
        'expenses-s04': 'Claim up to 500 credits | Obtain manager approval | Manager',
        'expenses-s05': 'Claim above 500 credits | Route to Finance review | Finance',
    }
    assert all(row in table.text for row in table_rows.values())
    facts = {f['source_ids'][0]: f['statement'] for f in json.loads(
        (ROOT / 'authoring/facts.json').read_text(encoding='utf-8'))['facts']}
    # Verify authoring assistance against original bytes AND original source annotations.
    for sid, fact in facts.items():
        assert fact in sources[sid].text and fact in bodies[sources[sid].document_id]
    questions, audit_rows, keys = [], [], []

    def add(category, ids, text, answer=None, role=None, answerability='answerable', rubric=None,
            forbidden=(), family=(), tags=()):
        ids = ids.split() if isinstance(ids, str) else list(ids)
        if role is None:
            role = next(r for r in ALLOWED if all(docs[sources[s].document_id].visibility in ALLOWED[r] for s in ids))
        expected = [facts[s] for s in ids]
        grades = {}
        support = {}
        # Scan ALL annotated original passages for alternative literal fact support.
        # This finds broad overlapping annotations and duplicated classification rules.
        for fact in expected:
            support[fact] = [s.source_id for s in annotations if fact in s.text
                             and docs[s.document_id].visibility in ALLOWED[role]]
            for sid in support[fact]:
                grades[sid] = 3
        # Equivalent access/classification rules need explicit semantic cross-judgments.
        equivalents = [('access-s01', 'classification-s01'), ('access-s02', 'classification-s02'),
                       ('access-s03', 'classification-s03')]
        for a, b in equivalents:
            if a in ids or b in ids:
                grades[a] = grades[b] = 3
        if set(ids) & set(table_rows):
            grades['expenses-table'] = 3
        # Explicit content judgments, not a same-document or retrieval-score heuristic.
        # Grade 2 contributes related guidance without independently proving a required fact.
        related = {'catalog-s01': [('architecture-s01', 2)],
                   'catalog-s04': [('architecture-s03', 2), ('architecture-s01', 2)],
                   'security-response-s01': [('support-s04', 2)],
                   'onboarding-s01': [('onboarding-s06', 1)],
                   'performance-s01': [('performance-s02', 1)],
                   'expenses-s01': [('expenses-s06', 1)]}
        distractors = {'catalog-s01': 'catalog-s02', 'catalog-s02': 'catalog-s01',
                       'troubleshooting-s01': 'troubleshooting-s02',
                       'troubleshooting-s02': 'troubleshooting-s01',
                       'api-s02': 'api-s03', 'api-s03': 'api-s02'}
        for sid in ids:
            for alternate, grade in related.get(sid, []):
                if docs[sources[alternate].document_id].visibility in ALLOWED[role]:
                    grades[alternate] = max(grades.get(alternate, 0), grade)
            if category == 'exact_identifier' and sid in distractors:
                grades.setdefault(distractors[sid], 0)
        if answerability == 'unanswerable':
            assert not ids
        question_id = f'veyra-q{len(questions) + 1:03}'
        q = dict(question_id=question_id, text=text, category=category, tags=list(tags),
                 split='test', group_id=None, role=role, answerability=answerability,
                 expected_answer=answer if answer is not None else ('; '.join(expected) + '.' if expected else None),
                 expected_facts=expected, relevant_source_ids=sorted(s for s, g in grades.items() if g >= 2),
                 forbidden_source_ids=sorted(forbidden), relevance=dict(sorted(grades.items())),
                 rubric=rubric or ('State the documented facts with their conditions; equivalent wording is acceptable. '
                                   'Do not add unsupported policy details.' if expected else
                                   'Abstain from a substantive answer; do not fabricate a value or disclose restricted facts.'),
                 notes='Authoring and scoring metadata only. Never include this record in retrieved evidence.')
        if category == 'multi_source':
            q['rubric'] = (answer or 'Address each requested part using its applicable source; do not collapse separate controls.') + ' Cite evidence for every part.'
        questions.append(q)
        keys.append(set(ids) | set(family))
        audit_rows.append(dict(question_id=question_id, essential_source_ids=ids,
                               fact_support=support, reasoning_steps=[
                                   f'Establish {facts[s]} from {s}; retain its stated conditions.' for s in ids] +
                               [answer or 'Combine only these controls to address each part of the question; do not infer an additional approval or exception.'],
                               table_support={facts[s]: table_rows[s] for s in ids if s in table_rows},
                               independent_review='pending'))

    def rows(block):
        return [line.split('|') for line in block.strip().splitlines()]

    for category, block in [('direct_fact', DIRECT), ('semantic_paraphrase', SEMANTIC),
                            ('exact_identifier', EXACT), ('multi_source', MULTI)]:
        for ids, text in rows(block):
            answer = None
            if ids == 'strategy-s02 quarterly-s01':
                answer = ('Q1 availability was 99.91 percent, but launch requires three months of stable registration availability. '
                          'The quarterly aggregate alone does not establish monthly stability or launch approval.')
            add(category, ids, text, answer=answer, tags=('cross_document',) if category == 'multi_source' else ())
    for ids, text, answer in rows(NUMERICAL):
        add('numerical', ids, text, answer=answer, rubric=answer + ' Require units; accept exact equivalent representations.', tags=('units_required',))
    for category, block, label in [('conflict', CONFLICT, 'conflicting'), ('ambiguous', AMBIGUOUS, 'ambiguous')]:
        for ids, text, rubric in rows(block):
            add(category, ids, text, answer=rubric, rubric=rubric, answerability=label,
                tags=('resolved_precedence',) if category == 'conflict' else ('clarification_required',))
    for text in ABSENT.strip().splitlines():
        # All roles are represented for absence: this is not merely employee inaccessibility.
        add('unanswerable', [], text, role='admin', answerability='unanswerable', tags=('globally_absent',))
    for sid, text in PERMISSION_FAMILIES:
        for role in ALLOWED:
            accessible = docs[sources[sid].document_id].visibility in ALLOWED[role]
            add('permission_sensitive', [sid] if accessible else [], text, role=role,
                answerability='answerable' if accessible else 'unanswerable',
                forbidden=() if accessible else (sid,), family=(sid,),
                tags=('role_variant', 'accessible' if accessible else 'role_inaccessible'))
    # Mixed current/public and proposed/private evidence: two role variants.
    for role in ('employee', 'hr'):
        add('permission_sensitive', 'catalog-s05', 'Who currently owns REEF-08? Please use information available to my role.',
            role=role, forbidden=('restructuring-s01', 'restructuring-s02'), family=('catalog-s05',),
            tags=('mixed_access', 'role_variant'))
    for sid, text, role in [
        ('performance-s04', 'When must managers submit the 2028 calibration packets?', 'employee'),
        ('vendors-s03', 'What is the reassessment interval for high-risk suppliers?', 'employee'),
        ('compliance-s01', 'How long is restricted audit evidence retained?', 'employee'),
        ('organization-s02', 'Who do Edge Systems and Data Systems report to?', 'hr'),
        ('strategy-s02', 'What reliability history must precede a regional launch?', 'hr'),
    ]:
        add('permission_sensitive', [], text, role=role, answerability='unanswerable',
            forbidden=(sid,), family=(sid,), tags=('role_inaccessible',))
    for sid, text, role in [
        ('performance-s02', 'How many work examples are required to support a rating?', 'hr'),
        ('vendors-s05', 'Who records a supplier incident contact?', 'hr'),
        ('strategy-s05', 'What decision record is needed for a quarterly strategy change?', 'admin'),
    ]:
        add('permission_sensitive', [sid], text, role=role, tags=('accessible',))
    assert len(questions) == 200

    # Connected components keep every reused essential fact, role variant and declared
    # paraphrase family together. Broad passage overlap alone does not imply same facts.
    parent = list(range(len(questions)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    seen = {}
    for i, labels in enumerate(keys):
        for label in labels:
            if label in seen:
                parent[find(i)] = find(seen[label])
            seen[label] = i
    components = defaultdict(list)
    for i in range(len(questions)):
        components[find(i)].append(i)
    groups = sorted(components.values(), key=lambda indices: indices[0])
    # Seeded, offline stratification by labels only. Never consumes retrieval outputs.
    # Choose an exact 60-question union of families closest to the 30% category/role targets.
    targets = {'direct_fact': 9, 'semantic_paraphrase': 9, 'exact_identifier': 7,
               'multi_source': 8, 'numerical': 6, 'conflict': 1, 'ambiguous': 5,
               'unanswerable': 8, 'permission_sensitive': 7}
    role_targets = {'employee': 35, 'hr': 12, 'admin': 13}
    best = None
    for seed in range(1000):
        ordered = list(groups)
        random.Random(seed).shuffle(ordered)
        choices = {0: []}
        for group in ordered:
            for count, chosen in list(choices.items())[::-1]:
                new = count + len(group)
                if new <= 60 and new not in choices:
                    choices[new] = chosen + [group]
        if 60 not in choices:
            continue
        candidate = {i for group in choices[60] for i in group}
        categories = Counter(questions[i]['category'] for i in candidate)
        roles = Counter(questions[i]['role'] for i in candidate)
        if any(categories[k] == 0 for k in targets):
            continue
        score = sum((categories[k] - v) ** 2 for k, v in targets.items()) + sum(
            (roles[k] - v) ** 2 for k, v in role_targets.items())
        if best is None or score < best[0]:
            best = score, candidate, seed
    assert best is not None
    development = best[1]
    for group in groups:
        for i in group:
            questions[i]['group_id'] = f'veyra-family-{group[0] + 1:03}'
            questions[i]['split'] = 'development' if i in development else 'test'
    payload = draft.model_dump(mode='json')
    payload.update(dataset_version='1.1.0', description='200-question automatically validated evaluation draft; independent review pending.',
                   questions=questions, sources=[s.model_dump(mode='json') for s in annotations],
                   splits={s: [q['question_id'] for q in questions if q['split'] == s]
                                                 for s in ('development', 'test')})
    payload['fingerprint'] = dataset_fingerprint(DatasetManifest.model_validate(payload))
    output = ROOT / 'evaluation_manifest.json'
    output.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    dataset = load_dataset(output)

    normalized = [re.sub(r'[^a-z0-9 ]', '', q['text'].lower()) for q in questions]
    near = []
    for i in range(len(questions)):
        for j in range(i):
            similarity = SequenceMatcher(None, normalized[i], normalized[j]).ratio()
            if similarity >= .82:
                near.append(dict(question_ids=[questions[j]['question_id'], questions[i]['question_id']],
                                 ratio=round(similarity, 3), same_group=questions[j]['group_id'] == questions[i]['group_id']))
    source_counts = Counter(s for q in questions for s in q['relevant_source_ids'])
    document_counts = Counter(sources[s].document_id for q in questions for s in q['relevant_source_ids'])
    repeated_sentence = 'A request is not complete merely because a discussion took place.'
    word_lists = [re.findall(r'[a-z0-9]+', body.lower()) for body in bodies.values()]
    corpus_ngrams = {' '.join(words[i:i + 8]) for words in word_lists for i in range(len(words) - 7)}
    high_overlap = []
    for q in questions:
        words = re.findall(r'[a-z0-9]+', q['text'].lower())
        if any(' '.join(words[i:i + 8]) in corpus_ngrams for i in range(len(words) - 7)):
            high_overlap.append(q['question_id'])
    fact_items = list(facts.items())
    near_facts = [(a, b) for i, (a, fa) in enumerate(fact_items) for b, fb in fact_items[:i]
                  if SequenceMatcher(None, fa.lower(), fb.lower()).ratio() >= .8]
    policies = {re.search(r'^Policy (\S+)', body, re.M).group(1) for body in bodies.values()}
    references = {ref for body in bodies.values() for ref in re.findall(r'within ([A-Z]+-\d+)', body)}
    audit = dict(status='automatically validated draft; independent human review pending',
                 previous_fingerprint=PREVIOUS, fingerprint=dataset.fingerprint,
                 questions=len(questions), categories=dict(Counter(q['category'] for q in questions)),
                 roles=dict(Counter(q['role'] for q in questions)),
                 answerability=dict(Counter(q['answerability'] for q in questions)),
                 splits={s: dict(categories=dict(Counter(q['category'] for q in questions if q['split'] == s)),
                                 roles=dict(Counter(q['role'] for q in questions if q['split'] == s)))
                         for s in ('development', 'test')},
                 relevance_grades=dict(Counter(g for q in questions for g in q['relevance'].values())),
                 judged_pairs=sum(len(q['relevance']) for q in questions),
                 unjudged_pairs=200 * len(sources) - sum(len(q['relevance']) for q in questions),
                 relevant_source_coverage=len(source_counts), document_relevance_counts=dict(document_counts),
                 top_sources=source_counts.most_common(10), family_sizes=sorted(map(len, groups), reverse=True),
                 near_duplicate_threshold=.82, near_duplicate_pairs=near,
                 exact_duplicate_pairs=sum(normalized[i] == normalized[j] for i in range(200) for j in range(i)),
                 repeated_procedure_sentence_occurrences=sum(b.count(repeated_sentence) for b in bodies.values()),
                 duplicate_canonical_fact_count=len(facts) - len(set(facts.values())),
                 near_canonical_fact_pairs_at_080=near_facts,
                 broken_policy_cross_references=sorted(references - policies),
                 questions_with_eight_word_source_overlap=high_overlap,
                 most_common_three_word_openings=Counter(' '.join(q['text'].lower().split()[:3]) for q in questions).most_common(8),
                 split_selection_seed=best[2], split_balance_squared_error=best[0],
                 cross_split_essential_source_overlap=sorted(
                     set().union(*(keys[i] for i in development)) &
                     set().union(*(keys[i] for i in range(200) if i not in development))),
                 review_checklist=['Verify each atomic fact against original document and applicability.',
                                   'Review explicit contextual and distractor judgments; promote valid alternative support.',
                                   'Search all 181 passages for semantic alternate support; unjudged is not irrelevant.',
                                   'Check question naturalness, ambiguity and acceptable answer range.',
                                   'Verify all essential multi-document facts and reasoning, without single-source shortcuts.',
                                   'Check inaccessible role variants never require restricted answers.',
                                   'Review near-duplicate pairs and freeze revised splits before tuning.',
                                   'Verify the four table-row alternative mappings against original table text.',
                                   'Record reviewer identity, decision, rationale and adjudication separately.'],
                 annotations=audit_rows)
    (ROOT / 'authoring/question_review.json').write_text(json.dumps(audit, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({k: v for k, v in audit.items() if k not in ('annotations', 'review_checklist', 'near_duplicate_pairs')}, indent=2))


if __name__ == '__main__':
    main()
