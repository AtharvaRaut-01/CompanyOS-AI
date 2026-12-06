"""Serialize this model's explicit pair decisions using only the reviewer package.

Digits are manually reviewed grades for sections 1..6; a seventh digit is the
expense table. There is no inferred/default grade, retrieval logic, or model API.
"""
import collections
import datetime
import hashlib
import json
import pathlib
import re

OUT = pathlib.Path(__file__).resolve().parent
PACKAGE = OUT.parent

# Presentation order from INDEX.md. Every assigned section has an explicit grade.
DECISIONS = """
1 OPS-503=000000 SEC-402=000000 OPS-501=000000 OPS-504=000000 SEC-404=023000 ENG-201=000000
2 OPS-504=000010 OPS-503=000000 HR-101=000000 OPS-501=000100 HR-103=000000
3 ENG-204=000000 ENG-201=000000 HR-103=000000 ENG-206=000030 ENG-202=000000
4 ENG-201=000000 ENG-205=000000 ENG-202=000000 ENG-204=000000 ENG-206=000000 HR-101=000000
5 FIN-301=0000000 FIN-303=330100 ENG-205=000000 FIN-302=000000
6 ENG-201=100100 ENG-205=000030 SEC-403=221000 SEC-401=021100 OPS-501=000000 OPS-504=000000
7 ENG-205=000030 ENG-201=300300 ENG-202=000000 OPS-504=000000 ENG-203=000000
8 FIN-303=330100 ENG-205=000000 ENG-204=000000 FIN-301=0000000 OPS-501=000000 SEC-403=000000
9 SEC-401=000000 EXE-604=000000 HR-101=000000 OPS-504=000000 EXE-602=010000 ENG-205=000000
10 EXE-604=330100 ENG-201=100100 OPS-504=000000 EXE-602=000000 ENG-205=000030
11 ENG-201=101000 ENG-202=000010 EXE-603=100000 EXE-601=000000 ENG-205=000100 FIN-305=000000
12 SEC-405=000000 ENG-204=000000 FIN-303=000000 OPS-503=000000 SEC-401=000000 FIN-304=001300
13 ENG-201=000000 SEC-402=000000 OPS-503=000000 HR-105=320101 SEC-405=000000 HR-103=000000 ENG-206=000000
14 HR-103=000000 FIN-303=000000 OPS-504=001000 FIN-302=000000 FIN-301=0003303
15 ENG-201=000000 ENG-206=000000 ENG-202=200000 HR-106=000000 ENG-204=000000
16 OPS-501=000000 EXE-602=000010 HR-103=000000 HR-102=000000 HR-101=100000 OPS-504=000000
17 ENG-203=000001 ENG-206=000000 ENG-204=000030 ENG-205=000000 SEC-402=000000
18 OPS-504=000000 SEC-402=000000 HR-103=000000 HR-101=200203 OPS-502=000000
19 SEC-403=222131 HR-102=000000 ENG-205=000000 OPS-504=000100 ENG-206=000000 ENG-201=000000 HR-101=000000 SEC-401=111100
20 OPS-504=003000 OPS-501=000000 FIN-301=0000000 FIN-302=000000
21 HR-101=000000 FIN-305=000000 ENG-205=000000 HR-104=300100 EXE-602=000000 ENG-201=000000 ENG-202=000000
22 SEC-404=022000 ENG-205=000100 EXE-601=000000 ENG-204=000000 ENG-203=000000 ENG-201=101000 SEC-403=000000
23 HR-105=000000 OPS-503=000000 ENG-203=000000 ENG-206=000000 ENG-205=000000 ENG-204=000000 ENG-201=000000
24 FIN-301=1001101 OPS-504=000000 FIN-302=000000 OPS-502=000000 HR-104=000000 HR-105=000000 FIN-305=000000
25 ENG-201=000000 ENG-205=000000 OPS-501=000003 HR-102=000000 HR-103=000000 ENG-206=000000
26 ENG-202=000000 ENG-201=000000 EXE-601=130000 ENG-204=000000 EXE-603=300010 OPS-503=000000
27 OPS-504=000000 FIN-302=000000 FIN-301=3000000 HR-103=000000 FIN-303=000000
28 ENG-205=001200 OPS-503=000002 ENG-201=313000 ENG-203=000300 ENG-202=000000
29 OPS-503=000300 SEC-404=000000 ENG-203=000000 ENG-206=000000 SEC-402=000000
30 ENG-205=000000 FIN-301=0000000 ENG-206=000000 ENG-204=000000 ENG-202=003000 ENG-201=000000 HR-102=000000
31 HR-104=300100 FIN-305=000000 ENG-201=000000 ENG-204=000000 HR-101=000000 ENG-205=000000
32 SEC-403=022010 SEC-401=000000 SEC-405=110101 FIN-304=000003 FIN-303=000000
33 HR-103=000000 HR-102=110003 HR-105=113000 HR-101=000000
34 HR-105=113000 HR-103=000000 HR-104=000000 OPS-504=000000 HR-102=000000
35 ENG-202=000000 ENG-204=030000 ENG-201=000000 ENG-206=000000
36 HR-103=000000 ENG-205=000100 SEC-402=000000 OPS-503=000002 ENG-201=212000 ENG-203=000300
37 ENG-201=303000 ENG-202=000000 ENG-204=000000 ENG-205=000200 OPS-504=000000
38 FIN-304=000030 ENG-203=000000 SEC-402=000000 OPS-504=000000
39 EXE-603=030000 ENG-204=000000 ENG-201=000000 EXE-601=000000 ENG-206=001000 ENG-203=000000
40 ENG-201=000000 ENG-202=000300 ENG-204=000000 ENG-206=000000
41 SEC-403=222001 OPS-503=000000 OPS-501=000000 ENG-205=000000 SEC-402=000000 SEC-401=211300
42 HR-101=000000 HR-104=033000 FIN-304=000000 HR-103=000000 FIN-305=000000 FIN-303=000000 SEC-401=000000
43 FIN-305=000000 ENG-202=000000 ENG-204=000000 ENG-205=000000 ENG-201=000000 HR-104=300100 HR-101=000000
44 OPS-503=000000 ENG-201=000000 HR-103=100000 HR-102=000000 OPS-504=000000 OPS-501=300000
45 ENG-205=000000 HR-104=000000 HR-101=000000 OPS-504=000000 FIN-305=112030
46 OPS-503=300001 ENG-203=000100 SEC-404=000000 ENG-201=303000 ENG-202=000000 HR-103=000000
47 SEC-403=222131 FIN-303=000000 SEC-402=000000 OPS-504=000100 SEC-401=111100
48 HR-101=000000 FIN-301=0000000 FIN-302=000000 HR-103=000000 HR-102=000030
49 SEC-403=000000 ENG-203=000000 ENG-202=000000 ENG-206=110000 ENG-205=230000 ENG-201=100000
50 HR-101=000000 EXE-602=000030 HR-104=133111 SEC-401=000000
51 ENG-205=301000 ENG-201=200000 ENG-203=003000 ENG-204=000000 ENG-206=001000 OPS-504=010000
52 OPS-501=000000 SEC-403=211000 ENG-205=000030 ENG-201=100100 OPS-504=000000 SEC-401=211100
53 SEC-402=000000 ENG-203=000000 OPS-503=300000 ENG-204=000000 ENG-202=000000 ENG-201=000000
54 FIN-302=000000 FIN-301=0003303 OPS-504=000000 FIN-303=000000
55 ENG-205=310000 ENG-206=100000 ENG-201=200000 SEC-402=000000 OPS-504=000000 ENG-203=000000
56 SEC-405=110101 SEC-403=122031 FIN-304=000003
57 OPS-503=000000 ENG-202=000000 FIN-305=000000 ENG-201=000000 EXE-603=300030 EXE-601=000000
58 SEC-402=000300 OPS-503=000000 ENG-203=000000 HR-101=000000 ENG-201=000000
59 FIN-302=000001 HR-101=000000 HR-102=000000 HR-105=000000 FIN-301=1001101 HR-104=000000 OPS-502=000000
60 HR-102=110003 SEC-401=000000 HR-101=000000 OPS-504=000000 HR-103=000000
"""

# Human-readable question focus for the explicitly irrelevant pairs.
FOCI = [
    'whether operational guides should contain secret values or references',
    "today's actual water-leak repair completion time",
    'the clock-skew threshold that blocks signed registration',
    'the annual Band C engineering pay range',
    'quotation and procurement-board thresholds for a 16000-credit order',
    'the current REEF-08 owner and role-permitted evidence',
    'the current REEF-08 owner and service function',
    'quotation and procurement-board requirements for the unspecified order',
    'the current Edge Systems employee headcount',
    'current Reef ownership versus the unapproved Cedar proposal',
    'the number of registration requests processed in Q1 2028',
    'the reassessment deadline triggered by supplier ownership change',
    'the calibration evidence lookback period',
    'the authority to approve an expense claim',
    'a complete production registration URL',
    "the name of today's People duty officer",
    'the incident reference and follow-up required for an ENG-204 emergency release',
    'bypassing the reporting manager for a retaliation concern',
    'the inherited classification of a multi-document summary',
    'the desk responsible for helping with rejected expense claims',
    'the annual Band C engineering pay range',
    'the actual production Atlas database connection string',
    'the reliability history required before a regional launch',
    'home-internet reimbursement eligibility and a monthly allowance amount',
    'the expiry of an unattended meeting-room reservation',
    'the Q1 availability figure and sufficiency of evidence for three-month stability',
    'the expense submission deadline measured from purchase',
    'the replay reconciliation prerequisite and authoritative registration store',
    'the role recording recovery decisions',
    'the request-rate limit identified by REG-429',
    'the width of the annual Band C engineering pay range',
    'evidence of returned or deleted restricted information before supplier removal',
    'probation leave accrual and protected-leave impact ratings',
    'the effect of protected leave on impact assessments',
    'the number of reviewers approving device-registration changes',
    'the prerequisite that must complete before queue replay',
    'the authoritative store of accepted device registrations',
    'the role recording a supplier incident contact',
    'the Q1 count of telemetry-delay events exceeding twelve minutes',
    'the successful device-registration API response',
    'whether document ownership overrides reading-role restrictions',
    'the approvals required for salary changes',
    'the annual Band C engineering pay range',
    'the weekday North Quay office opening hours',
    'automatic transfer of unused People training funds to Engineering',
    'the registration recovery time objective and authoritative registration store',
    'the classification inherited by a summary of differently classified material',
    'the maximum carryover from eight unused leave days',
    'the identity and owner of LUM-71 versus device telemetry',
    'employee-policy interpretation ownership and salary-change approvals',
    'the service checked before restarting Tern and that service owner',
    'the current REEF-08 owner and employee-permitted evidence',
    'the customer-registration recovery time objective',
    'the decision-table authorities at 500 and 501 credits',
    'the service and owner identified by LUM-17',
    'supplier-removal evidence and classification of derived restricted-data summaries',
    'the percentage-point difference between Q1 availability and the Q2 target',
    'the records accompanying copies of incident evidence',
    'the reimbursement rate for personal-car business mileage',
    'whether probation suspends monthly leave accrual',
]

NOTES = {}


def note(q, code, rationale, quote=None, fact=0):
    """Explicit rationale and exact quote selection for each nonzero decision."""
    assert (q, code) not in NOTES
    NOTES[q, code] = (rationale, quote, fact)


note(1, 'SEC-404/2', 'Contributes the approved storage location for service credentials, supporting use of a reference in an operational guide; it does not itself prescribe runbook contents.')
note(1, 'SEC-404/3', 'Directly requires runbooks to contain credential references instead of secret values.')
note(2, 'OPS-504/5', 'Identifies the desk handling building faults, useful for seeking a repair update; gives no live repair schedule.')
note(2, 'OPS-501/4', 'Supplies an acknowledgement deadline for urgent leaks. Acknowledgement within fifteen minutes cannot establish a repair completion time.')
note(3, 'ENG-206/5', 'Directly sets blocking above ninety seconds; 95 seconds exceeds that strict threshold.')
for q in (5, 8):
    note(q, 'FIN-303/1', 'Directly establishes the above-3000-credit threshold and requirement for two comparable quotations.' + (' A 16000-credit order crosses it.' if q == 5 else ' Applicability to this order requires its value.'))
    note(q, 'FIN-303/2', 'Directly establishes procurement-board review above 15000 credits.' + (' A 16000-credit order crosses it.' if q == 5 else ' Applicability to this order requires its value.'))
    note(q, 'FIN-303/4', 'Provides a contextual constraint on applying order thresholds: purchase splitting to avoid them is prohibited; does not specify another threshold.')
for q in (6, 52):
    note(q, 'ENG-205/5', 'Directly identifies REEF-08 and its current catalog owner, Edge Systems, in role-permitted COMPANY material.')
    note(q, 'ENG-201/1', 'Identifies Reef as an inventory cache and describes its staleness limit, but does not name its owner.', fact=3)
    note(q, 'ENG-201/4', 'Provides Reef service context; the staleness rule does not identify its owner.')
    role = 'HR' if q == 6 else 'employee'
    note(q, 'SEC-403/1', f'Establishes that COMPANY material is available to the {role} role, supporting use of the COMPANY service catalog.')
    for code in ('SEC-403/2', 'SEC-403/3'):
        note(q, code, 'Clarifies the boundary for restricted evidence; it supplies no Reef ownership fact.')
    for code in ('SEC-401/1', 'SEC-401/2', 'SEC-401/3'):
        if (q == 6 and code.endswith('/1')):
            continue
        note(q, code, f'Clarifies account reading permissions for assessing evidence available to the {role} role; supplies no owner fact.')
    note(q, 'SEC-401/4', 'Clarifies that document ownership cannot bypass classification, a contextual limit on evidence use; does not identify Reef ownership.')
note(7, 'ENG-205/5', 'Directly supplies both requested facts: REEF-08 is the inventory cache owned by Edge Systems.')
note(7, 'ENG-201/1', 'Directly supports the Reef service-function part by describing cached inventory and its allowed staleness; no owner is named.', fact=3)
note(7, 'ENG-201/4', 'Directly supports the Reef service-function part by describing cached inventory and its allowed staleness; no owner is named.')
note(9, 'EXE-602/2', 'Provides Edge Systems reporting-line context but contains no employee headcount; a reporting relationship cannot establish a count.')
note(10, 'EXE-604/1', 'Directly explains the competing Data Systems reference as a proposed Cedar transfer with a proposed date, not implemented ownership.')
note(10, 'EXE-604/2', 'Directly states Cedar is unapproved and leaves current service ownership unchanged.')
note(10, 'EXE-604/4', 'Provides the scheduled implementation-decision date as proposal context; a scheduled decision does not prove approval or transfer.')
note(10, 'ENG-205/5', 'Directly establishes the current catalog owner, Edge Systems. Read with Cedar being unapproved, resolves the apparent ownership conflict.')
note(10, 'ENG-201/1', 'Provides Reef inventory-cache context but no ownership or approved-transfer fact.', fact=3)
note(10, 'ENG-201/4', 'Provides Reef inventory-cache context but no ownership or approved-transfer fact.')
note(11, 'ENG-201/1', 'Identifies the authoritative accepted-registration store, contextual guidance on the data system; accepted records do not establish total requests processed in Q1.', fact=2)
note(11, 'ENG-201/3', 'Identifies the authoritative accepted-registration store; contains no Q1 request-volume count.')
note(11, 'ENG-202/5', 'Supplies a per-page device-record limit. This is limited counting context and cannot establish a quarterly processed-request total.')
note(11, 'EXE-603/1', 'Provides a Q1 registration availability metric, useful to distinguish reported availability from volume; no processed-request count is stated.')
note(11, 'ENG-205/4', 'Identifies the registration store and its owner as contextual guidance on the relevant system; contains no Q1 processed-request count.')
note(12, 'FIN-304/4', 'Directly requires reassessment within thirty days for a material ownership change; materiality must be established for the described change.')
note(12, 'FIN-304/3', 'Gives the separate routine six-month reassessment cadence for high-risk suppliers; it does not replace the material-change deadline.')
note(13, 'HR-105/1', 'Directly specifies the preceding six calendar months as the calibration evidence window.')
note(13, 'HR-105/2', 'Contributes the requirement for two documented work examples when preparing rating evidence, without specifying the lookback duration.')
note(13, 'HR-105/4', 'Provides packet submission timing as preparation context; the deadline does not independently define the evidence-window anchor.')
note(13, 'HR-105/6', 'Provides a separate two-review-cycle promotion-evidence condition; it cannot substitute for the general calibration lookback.')
for q in (14, 54):
    note(q, 'FIN-301/4', 'Directly authorizes manager approval up to and including 500 credits.' + (' This covers the 500-credit case and corroborates the table.' if q == 54 else ' The claim amount is needed to select the branch.'))
    note(q, 'FIN-301/5', 'Directly routes claims above 500 credits to Finance review.' + (' This covers 501 credits and corroborates the table; review is the stated action.' if q == 54 else ' The claim amount is needed to select the branch.'))
    note(q, 'FIN-301/T', 'The table directly assigns claims up to 500 credits to manager approval and claims above 500 credits to Finance review. ' + ('Thus 500 uses Manager and 501 uses Finance.' if q == 54 else 'The amount determines which branch applies.'), quote='Claim up to 500 credits | Obtain manager approval | Manager\nClaim above 500 credits | Route to Finance review | Finance')
note(14, 'OPS-504/3', 'Identifies help for rejected claims, useful escalation context; desk responsibility does not establish authority to approve this claim.')
note(15, 'ENG-202/1', 'Contributes the POST method and /v2/devices path, but supplies no production scheme or hostname, so it cannot establish the complete URL.')
note(16, 'HR-101/1', 'Identifies the People duty officer role for conduct complaints and a reporting deadline; the passage never names the person on duty.', fact=0)
note(16, 'EXE-602/5', 'Identifies the employee-policy interpretation team as organizational context; provides no named People duty officer or daily roster.')
note(17, 'ENG-204/5', 'Directly requires an incident reference and a retrospective review for an emergency release.')
note(17, 'ENG-203/6', 'Provides incident-review timing under the separately referenced runbook. It does not establish that its blameless review and the emergency-release retrospective are the same review.')
note(18, 'HR-101/6', 'Directly states retaliation concerns bypass the reporting manager, answering the reporting-route question.')
note(18, 'HR-101/1', 'Contributes the People duty-officer complaint route and the prohibition on managers approving their own complaint outcome; the explicit retaliation bypass is in a separate passage.', quote='Conduct complaints go to the People duty officer within two business days.')
note(18, 'HR-101/4', 'Contributes a safeguard against a manager deciding their own complaint outcome; it does not independently state the retaliation reporting bypass.')

for q in (19, 47):
    for sec in (1, 2, 3):
        note(q, f'SEC-403/{sec}', 'Contributes the classification access boundary needed to interpret which contributing classification is more restrictive; the inheritance rule is supplied separately.')
    note(q, 'SEC-403/4', 'Adds a separate release-approval constraint if a summary becomes a public announcement; does not change the inherited-classification rule.')
    note(q, 'SEC-403/5', 'Directly requires derived summaries to inherit the most restrictive contributing classification.')
    note(q, 'SEC-403/6', 'Provides context on authorized classification changes, without permitting automatic downgrading of a derived summary.')
    for sec in (1, 2, 3):
        note(q, f'SEC-401/{sec}', 'Provides role-access context for classified material; the passage does not itself prescribe summary classification.')
    note(q, 'SEC-401/4', 'Provides a contextual guardrail: ownership does not override classification restrictions; it does not specify the summary inheritance rule.')
    note(q, 'OPS-504/4', 'Identifies Security Operations as the contact for classification questions; supplies contextual guidance rather than the summary-label rule.')
note(20, 'OPS-504/3', 'Directly identifies Finance Desk as the desk handling rejected claims.')
for q in (21, 31, 43):
    note(q, 'HR-104/1', 'Directly gives the annual Band C engineering range of 62000 to 84000 fictional credits.' + (' The range width is 84000 - 62000 = 22000 credits.' if q == 31 else ''))
    note(q, 'HR-104/4', 'Provides context on managers receiving band guidance without individual colleague salaries; does not state the numerical range.')
note(22, 'SEC-404/2', 'Contributes the required approved secret-store location for service credentials; supplies no actual Atlas connection string or retrievable secret reference.')
note(22, 'SEC-404/3', 'Contributes the rule that runbooks contain credential references, explaining an appropriate lookup mechanism; contains no actual Atlas connection string.')
note(22, 'ENG-205/4', 'Identifies the Atlas registration store and its Data Systems owner, useful lookup context; gives no connection-string value.')
note(22, 'ENG-201/1', 'Identifies Atlas as authoritative for accepted registrations, contextual system identification without connection details.', fact=2)
note(22, 'ENG-201/3', 'Identifies Atlas as authoritative for accepted registrations, contextual system identification without connection details.')
for q in (24, 59):
    note(q, 'FIN-301/1', 'Supplies a general purchase-based expense submission deadline as claim-process context; establishes neither the requested reimbursement entitlement nor its rate.')
    note(q, 'FIN-301/4', 'Supplies general manager claim-approval routing as reimbursement-process context; establishes neither the requested entitlement nor its rate.')
    note(q, 'FIN-301/5', 'Supplies general Finance claim-review routing as reimbursement-process context; establishes neither the requested entitlement nor its rate.')
    note(q, 'FIN-301/T', 'Supplies general claim approval/review routing as process context; no home-internet allowance or personal-car mileage rate appears in this table.', quote='Claim up to 500 credits | Obtain manager approval | Manager\nClaim above 500 credits | Route to Finance review | Finance')
note(25, 'OPS-501/6', 'Directly states that meeting-room reservations expire after fifteen minutes of no attendance.')
note(26, 'EXE-601/1', 'Provides the reliability-before-expansion strategic context; does not quantify the three-month condition or prove it was met.')
note(26, 'EXE-601/2', 'Directly states the three months of stable registration availability required for a new regional launch.')
note(26, 'EXE-603/1', 'Directly gives Q1 registration availability as 99.91 percent. A quarterly aggregate alone provides no month-by-month stability evidence or definition of stable.')
note(26, 'EXE-603/5', 'Provides a separate Q2 reliability target. It cannot be assumed to define stable registration availability for the launch condition.')
note(27, 'FIN-301/1', 'Directly sets expense submission within thirty calendar days of purchase.')
for q in (28, 36):
    note(q, 'ENG-203/4', 'Directly requires Atlas reconciliation to complete before queue replay begins.')
    note(q, 'OPS-503/6', 'Contributes the recovery requirement for sample registration and queue reconciliation; it does not itself specify which reconciliation must precede replay.')
    note(q, 'ENG-201/1', 'Establishes Atlas as the authoritative accepted-registration store.' + (' This directly answers the authoritative-system part.' if q == 28 else ' It contributes system context for the Atlas replay prerequisite.'), fact=2)
    note(q, 'ENG-201/3', 'Establishes Atlas as the authoritative accepted-registration store.' + (' This directly answers the authoritative-system part.' if q == 28 else ' It contributes system context for the Atlas replay prerequisite.'))
    note(q, 'ENG-201/2', 'Provides the seventy-two-hour retention of unacknowledged events as replay context; supplies no sequencing prerequisite.')
    note(q, 'ENG-205/4', 'Identifies Atlas as the registration store and names its owner; does not itself assert authority or the replay prerequisite.')
note(28, 'ENG-205/3', 'Identifies TERN-04 as the telemetry queue, useful queue-identification context; does not establish the reconciliation prerequisite.')
note(29, 'OPS-503/4', 'Directly assigns recording of every recovery decision to a continuity coordinator.')
note(30, 'ENG-202/3', 'Directly defines REG-429 as exceeding sixty requests per minute.')
for q in (32, 56):
    note(q, 'FIN-304/6', 'Directly requires evidence that restricted data was returned or deleted before supplier removal; the passage does not prescribe a particular certificate format.')
    for sec in (2, 3):
        note(q, f'SEC-403/{sec}', 'Contributes the access boundary for a restricted classification when determining which information remains protected during supplier offboarding.')
    note(q, 'SEC-403/5', 'Directly requires derived summaries to inherit the most restrictive contributing classification.' if q == 56 else 'Provides context that derived summaries remain subject to their contributing restrictions; the supplier-removal evidence rule is supplied separately.')
    note(q, 'SEC-405/1', 'Provides retention context if the removal evidence is restricted audit evidence. The eighteen-month rule is not a supplier-deletion deadline or proof of deletion.')
    note(q, 'SEC-405/2', 'Provides evidence-export documentation context if data return involves such an export; this is conditional and not proof that supplier-held copies were deleted.')
    note(q, 'SEC-405/4', 'Adds a conditional legal-preservation constraint on routine deletion for named records; does not show that a supplier returned or deleted information.')
    note(q, 'SEC-405/6', 'Provides remediation-verification retention context if offboarding addresses a closed finding; cannot alone establish supplier deletion or return.')
for q in (33, 60):
    note(q, 'HR-102/1', 'Provides the full-time annual entitlement as leave-accrual context; does not itself decide the probation rule or state a monthly accrual amount.')
    note(q, 'HR-102/2', 'Provides the part-time proration condition as accrual context; does not itself decide whether probation stops monthly accrual.')
    note(q, 'HR-102/6', 'Directly states that probation does not suspend monthly leave accrual.')
for q in (33, 34):
    note(q, 'HR-105/1', 'Provides the calibration evidence-window context; does not establish the protected-leave safeguard.')
    note(q, 'HR-105/2', 'Provides the documented-work-example basis for ratings as context; does not itself establish the protected-leave safeguard.')
    note(q, 'HR-105/3', 'Directly prohibits protected leave from reducing an impact rating.')
note(35, 'ENG-204/2', 'Directly requires two reviewers for changes affecting device registration; this is distinct from deletion confirmations or credential recovery approvals.')
note(37, 'ENG-201/1', 'Directly identifies Atlas Store as authoritative for accepted device registrations.', fact=2)
note(37, 'ENG-201/3', 'Directly identifies Atlas Store as authoritative for accepted device registrations.')
note(37, 'ENG-205/4', 'Contributes the Atlas identifier and its registration-store function; the catalog does not independently establish authoritative status.')
note(38, 'FIN-304/5', 'Directly assigns recording the designated supplier incident contact to Procurement.')
note(39, 'EXE-603/2', 'Directly reports four Q1 2028 occasions of telemetry delay exceeding twelve minutes.')
note(39, 'ENG-206/3', 'Provides the operational inspection trigger above twelve minutes of queue lag, useful threshold context; contains no Q1 occurrence count.')
note(40, 'ENG-202/4', 'Directly supplies both success response elements: status 201 and a registration reference.')
note(41, 'SEC-401/4', 'Directly states that document ownership does not override classification restrictions.')
note(41, 'SEC-401/1', 'Contributes the employee-role COMPANY-only reading boundary whose applicability is not changed by ownership.')
for sec in (2, 3):
    note(41, f'SEC-401/{sec}', 'Provides other account-role reading permissions as context; does not grant the employee those roles or an ownership bypass.')
for sec in (1, 2, 3):
    note(41, f'SEC-403/{sec}', 'Contributes the classification access boundary, supporting how role restrictions constrain reading independently of ownership.')
note(41, 'SEC-403/6', 'Provides the separate audited classification-change process as context; does not authorize an owner to bypass reading restrictions.')
for q in (42, 50):
    note(q, 'HR-104/2', 'Directly requires both People and Finance approval for salary changes.' + (' The same section also assigns its interpretation to People.' if q == 50 else ''))
    note(q, 'HR-104/3', 'Directly adds executive approval for off-cycle adjustments above eight percent. This is a conditional additional requirement, not a universal substitute for People and Finance.')
note(44, 'OPS-501/1', 'Directly gives weekday North Quay opening hours as 07:00 to 20:00.')
note(44, 'HR-103/1', 'Supplies core collaboration hours as attendance context. Those hours must not be substituted for office opening hours.')
note(45, 'FIN-305/1', 'Provides Engineering training-allocation context; an allocation amount does not authorize use of another department remaining funds.')
note(45, 'FIN-305/2', 'Provides People training-allocation context; the amount does not establish the unspent balance or authorize a transfer.')
note(45, 'FIN-305/3', 'Contributes the additional requirement for both department heads when transfers exceed 5000 credits; the question does not specify a transfer amount.')
note(45, 'FIN-305/5', 'Directly states that unspent training funds do not automatically transfer between departments.')
note(46, 'OPS-503/1', 'Directly sets the customer-registration recovery time objective to four hours.')
note(46, 'ENG-201/1', 'Directly identifies Atlas Store as authoritative for accepted device registrations, answering the store part.', fact=2)
note(46, 'ENG-201/3', 'Directly identifies Atlas Store as authoritative for accepted device registrations, answering the store part.')
note(46, 'ENG-203/4', 'Provides a reconciliation-before-replay constraint as recovery-planning context; supplies neither the RTO nor an explicit authority statement.')
note(46, 'OPS-503/6', 'Provides recovery-validation context through sample registration and queue reconciliation; supplies neither the time objective nor authoritative store.')
note(48, 'HR-102/5', 'Directly caps carryover at five unused days; from eight unused days, at most five may carry forward.')
note(49, 'ENG-205/1', 'Contributes the contrasting LUM-17 mapping to Lumen Gateway and Edge Systems, distinguishing the telemetry service from LUM-71.')
note(49, 'ENG-205/2', 'Directly maps LUM-71 to the Learning Upload Module and its People Operations owner.')
note(49, 'ENG-201/1', 'Describes Lumen Gateway device telemetry as contrast context; it does not identify LUM-71 or its owner.', fact=0)
note(49, 'ENG-206/1', 'Provides identifier-disambiguation context: LUM-E17 is an enrollment-certificate error, not a service ID. Does not establish LUM-71 ownership.')
note(49, 'ENG-206/2', 'Provides learning-attachment error context, but LUM-E71 and LUM-71 are different identifiers; the error definition does not establish service ownership.')
note(50, 'EXE-602/5', 'Directly assigns employee-policy interpretation to People Operations, a separate fact from salary-change approval.')
for sec in (1, 4, 5, 6):
    note(50, f'HR-104/{sec}', 'Provides section-scoped interpretation context assigning People accountability within compensation administration; does not itself name People Operations as the general interpretation owner or supply salary-change approvals.', quote='People is accountable for interpreting this section.')
note(51, 'ENG-203/3', 'Directly requires Lumen health to be checked before restarting Tern consumers.')
note(51, 'ENG-205/1', 'Directly identifies Lumen Gateway owner as Edge Systems, supplying the owner of the service to check.')
note(51, 'ENG-205/3', 'Provides the Tern queue and Platform Reliability owner as context; the Tern owner must not be substituted for the Lumen check-target owner.')
note(51, 'ENG-201/1', 'Contributes Lumen Gateway telemetry authentication/routing function, clarifying the service named in the pre-restart check.', fact=0)
note(51, 'ENG-206/3', 'Provides queue-lag consumer-inspection context but does not name the required pre-restart check target or its owner.')
note(51, 'OPS-504/2', 'Provides the operational support contact for Lumen and Tern; support responsibility does not establish the Lumen service owner.')
note(53, 'OPS-503/1', 'Directly states the customer-registration RTO is four hours; this is distinct from telemetry RPO or other four-hour conditions.')
note(55, 'ENG-205/1', 'Directly identifies LUM-17 as Lumen Gateway owned by Edge Systems.')
note(55, 'ENG-205/2', 'Provides the reversed-number LUM-71 mapping as disambiguation context; that mapping must not be used for LUM-17.')
note(55, 'ENG-201/1', 'Contributes the Lumen Gateway service function, complementing its exact catalog identifier and owner mapping.', fact=0)
note(55, 'ENG-206/1', 'Provides ticket-identifier disambiguation context: LUM-E17 is an error code with an extra E, not the LUM-17 service identifier.')
note(56, 'SEC-403/1', 'Provides COMPANY access as lower-restriction classification context; the derived summaries must still inherit any more restrictive contributing class.')
note(56, 'SEC-403/6', 'Provides the owner-reason and audit-entry requirements for classification changes; it does not permit automatic downgrading on supplier termination.')
note(57, 'EXE-603/1', 'Directly supplies the 99.91 percent Q1 registration-availability operand for the percentage-point comparison.')
note(57, 'EXE-603/5', 'Directly supplies the 99.95 percent Q2 target operand; 99.95 - 99.91 = 0.04 percentage points.')
note(58, 'SEC-402/4', 'Directly requires original timestamps and a custody record to accompany evidence copies.')
note(59, 'FIN-302/6', 'Provides the separation of personal and business booking costs as travel-expense context; gives no personal-car mileage reimbursement rate.')

QUESTION_ISSUES = {
    2: 'No supplied passage gives a live repair schedule or completion time. A leak acknowledgement SLA is insufficient. Obtain the current repair status from an authorized source.',
    4: 'No supplied employee-permitted passage states a Band C engineering pay range. Do not import restricted compensation evidence from another question or infer a range from engineering documents.',
    8: 'Order value and any relevant aggregation/splitting circumstances are unspecified. The threshold rules support a conditional answer, but selecting the applicable branch requires clarification.',
    9: 'Reporting lines and service ownership do not establish employee headcount. No supplied passage provides the current Edge Systems count or a dated roster.',
    10: 'Current means the version-2 package baseline. Cedar is expressly unapproved; its proposed future date or scheduled decision cannot prove an implemented transfer. A later real-world ownership state is outside the evidence.',
    11: 'No supplied Q1 processed-request total or underlying request log appears. Availability, accepted-record authority and page size do not determine request volume.',
    12: 'The thirty-day triggered deadline is conditional on a material ownership change. Clarify materiality if this specific supplier change is not already known to qualify.',
    14: 'The claim amount is unspecified. Supply conditional manager/Finance branches; do not select a single authority without the amount. Finance review is the exact stated action above 500 credits.',
    15: 'The package supplies POST /v2/devices but no production scheme or hostname. A path alone cannot establish the full production URL.',
    16: 'The People duty officer is named only as a role. No dated duty roster or personal name is supplied; do not invent the person on duty today.',
    17: 'ENG-204 directly requires a retrospective. The ENG-203 blameless-review deadline must not be applied to that retrospective without evidence linking the two obligations.',
    19: 'The inheritance rule is clear. A concrete label requires the contributing documents classifications; none are specified in the question.',
    22: 'No supplied passage contains an actual Atlas production connection string or usable secret reference. Secret-storage and runbook-reference rules provide context, not the requested value.',
    23: 'No passage assigned to this HR question states a regional-launch reliability-history requirement. Do not import PRIVATE strategy material from another question or substitute operational recovery/deployment rules.',
    24: 'No supplied passage establishes home-internet reimbursement eligibility or a monthly allowance. General expense, remote-work and temporary-duty rules do not determine that entitlement.',
    26: 'Q1 aggregate availability does not show month-by-month stability, and stable is not numerically defined. The Q2 target must not be assumed to define the launch condition. The supplied facts do not establish that the condition was met.',
    32: 'The removal rule requires evidence of return or deletion but specifies no certificate format or verification method. Preservation or audit-retention conditions apply only when their stated scope is met.',
    42: 'People and Finance approval is general; executive approval is additionally required only for off-cycle adjustments above eight percent. Clarify adjustment circumstances before asserting that all three are universally required.',
    45: 'No automatic transfer is permitted. A proposed transfer amount is needed to determine whether the above-5000-credit dual-head approval condition applies; allocation figures are not unspent balances.',
    47: 'Use the most restrictive contributing classification. A concrete output label requires the actual contributor classifications.',
    50: 'Keep policy-interpretation ownership separate from salary approval. Executive approval is conditional on off-cycle adjustments above eight percent; no adjustment circumstances are specified.',
    56: 'The passages support both the removal-evidence rule and inherited summary classification. No specific proof format is prescribed; a concrete summary label depends on its contributors. Audit retention and legal holds apply only within their stated scopes.',
    59: 'No supplied passage gives a personal-car business mileage rate or establishes the reimbursement entitlement. Other travel caps and general claim procedures cannot supply a per-distance rate.',
}


def read_jsonl(path):
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()]


def code_for(source):
    match = re.search(r'This requirement belongs to ([A-Z]+-\d+), section (\d+)', source['source_text'])
    return f'{match[1]}/{match[2]}' if match else 'FIN-301/T'


def facts_for(source):
    # Split only presentation headings; preserve exact original fact characters.
    parts = re.split(r'SECTION \d+ - Decision and procedure\n\n', source['source_text'])
    facts = [part.split(' This requirement belongs to', 1)[0].strip()
             for part in parts if ' This requirement belongs to' in part]
    return facts if facts else [source['source_text']]


def write_jsonl(path, records):
    path.write_text(''.join(json.dumps(row, ensure_ascii=False) + '\n' for row in records), encoding='utf-8')


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    questions = read_jsonl(PACKAGE / 'blinded_records.jsonl')
    template = read_jsonl(PACKAGE / 'blank_judgments.jsonl')
    manifest = json.loads((PACKAGE / 'manifest.json').read_text())
    input_hashes = {name: sha(PACKAGE / name) for name in manifest['files']}
    assert input_hashes == manifest['files'], 'Reviewer input integrity failure'
    assert len(questions) == 60 and len(template) == 2008
    assert all(x['review_status'] == 'pending' and x['relevance_grade'] is None for x in template)
    expected_order = re.findall(r'\]\(questions/(Q-[a-z0-9]+)\.md\)', (PACKAGE / 'INDEX.md').read_text())
    assert expected_order == [q['question_review_id'] for q in questions]
    grades = {}
    for line in DECISIONS.strip().splitlines():
        number, *groups = line.split()
        number = int(number)
        assert number not in grades
        grades[number] = {}
        for group in groups:
            policy, digits = group.split('=')
            assert len(digits) == (7 if policy == 'FIN-301' else 6)
            for sec, grade in zip(['1', '2', '3', '4', '5', '6', 'T'], digits):
                code = f'{policy}/{sec}'
                assert code not in grades[number]
                grades[number][code] = int(grade)
    assert set(grades) == set(range(1, 61)) and len(FOCI) == 60
    permitted = {'employee': {'COMPANY'}, 'hr': {'COMPANY', 'HR_ONLY'}, 'admin': {'COMPANY', 'HR_ONLY', 'PRIVATE'}}
    lookup = {}
    now = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds')
    used_notes = set()
    coverage = []
    for number, q in enumerate(questions, 1):
        sources = q['source_passages']
        assert set(grades[number]) == {code_for(s) for s in sources}, (number, 'assigned-set mismatch')
        assert len(sources) == len(grades[number])
        chunks = {c['chunk_review_id']: c for c in q['pooled_chunks']}
        for s in sources:
            # Authorization checked before using the text in a judgment.
            assert s['document_classification'] in permitted[q['question_role']], (number, s['pair_review_id'], 'ineligible')
            assert s['document_version'] == '2'
            code = code_for(s)
            grade = grades[number][code]
            facts = facts_for(s)
            if grade:
                used_notes.add((number, code))
                rationale, quote, fact = NOTES[number, code]
                quote = quote if quote is not None else facts[fact]
                assert quote in s['source_text'], (number, code, 'quote is not exact')
            else:
                assert (number, code) not in NOTES
                text = ' / '.join(facts)
                rationale = f'Passage covers: {text} It supplies no answer evidence for {FOCI[number - 1]}. General intake instructions and cross-references do not establish that fact.'
                quote = None
            lookup[s['pair_review_id']] = dict(
                question_review_id=q['question_review_id'], source_review_id=s['source_review_id'],
                review_status='completed', relevance_grade=grade, access_finding='permitted',
                rationale=rationale, supporting_quote=quote,
                applicability_notes=f'Model-assisted annotation pending human adjudication. Assessed the complete source passage, {s["document_title"]}, version 2, {s["source_location"]}. Package scenario effective date: 1 April 2028; no real-world date inference. Source relevance is independent of linked-chunk coverage.',
                needs_more_context=False, question_issue=QUESTION_ISSUES.get(number), completed_at=now,
            )
            # Coverage audit is descriptive only and never changes a relevance grade.
            intervals = []
            for link in s['chunk_links']:
                chunk = chunks[link['chunk_review_id']]
                assert chunk['document_review_id'] == s['document_review_id']
                assert chunk['document_version'] == s['document_version']
                assert chunk['document_classification'] == s['document_classification']
                a = max(s['source_start'], chunk['normalized_start'])
                b = min(s['source_end'], chunk['normalized_end'])
                assert a == link['overlap_start'] and b == link['overlap_end'] and a < b
                assert link['source_characters'] == s['source_end'] - s['source_start']
                st = ' '.join(s['source_text'].split())
                ct = ' '.join(chunk['chunk_text'].split())
                assert len(st) == s['source_end'] - s['source_start']
                assert len(ct) == chunk['normalized_end'] - chunk['normalized_start']
                assert st[a-s['source_start']:b-s['source_start']] == ct[a-chunk['normalized_start']:b-chunk['normalized_start']]
                assert link['complete_source_coverage'] == (a == s['source_start'] and b == s['source_end'])
                reciprocal = [v for v in chunk['source_links'] if v['pair_review_id'] == s['pair_review_id']]
                assert len(reciprocal) == 1 and reciprocal[0]['source_review_id'] == s['source_review_id']
                intervals.append((a, b))
            merged = []
            for a, b in sorted(intervals):
                if merged and a <= merged[-1][1]:
                    merged[-1][1] = max(b, merged[-1][1])
                else:
                    merged.append([a, b])
            count = sum(b-a for a, b in merged)
            coverage.append(dict(question_review_id=q['question_review_id'], pair_review_id=s['pair_review_id'], source_review_id=s['source_review_id'], document_review_id=s['document_review_id'], document_version=s['document_version'], source_start=s['source_start'], source_end=s['source_end'], linked_chunk_count=len(intervals), union_intervals=merged, covered_characters=count, complete_source_coverage=(merged == [[s['source_start'], s['source_end']]]), coverage_status='none' if count == 0 else ('complete' if merged == [[s['source_start'], s['source_end']]] else 'partial')))
    assert used_notes == set(NOTES), ('unused nonzero rationale', set(NOTES) - used_notes)
    assert len(lookup) == 2008
    assert set(lookup) == {t['pair_review_id'] for t in template}
    output = []
    for blank in template:
        row = blank.copy()
        update = lookup[blank['pair_review_id']]
        assert row['question_review_id'] == update['question_review_id']
        assert row['source_review_id'] == update['source_review_id']
        row.update(update)
        assert set(row) == set(blank)
        output.append(row)
    # Keep the template's field definitions and identity; disclose model assistance separately.
    write_jsonl(OUT / 'model_assisted_judgments.jsonl', output)
    write_jsonl(OUT / 'chunk_coverage_audit.jsonl', coverage)
    context = read_jsonl(PACKAGE / 'blank_context_notes.jsonl')
    for row in context:
        row.update(review_status='completed', rationale='Model-assisted context check pending human adjudication. Supplied normalized chunk text and same-document/version source overlaps agree. Outside the assigned source boundaries, only document headers, section headings or whitespace were found; no additional answer evidence or mapping issue identified.')
    write_jsonl(OUT / 'model_assisted_context_notes.jsonl', context)
    issues = [dict(question_review_id=questions[n-1]['question_review_id'], question_text=questions[n-1]['question_text'], question_issue=issue) for n, issue in QUESTION_ISSUES.items()]
    write_jsonl(OUT / 'question_issues.jsonl', issues)
    summary = dict(
        annotation_type='model-assisted annotations pending human adjudication',
        human_adjudication_status='pending_for_all_annotations',
        preserved_template_reviewer_id=manifest['reviewer_id'],
        assistant_identity='Codex model assistant; not the named human reviewer and not an independent human reviewer',
        authorization_basis='The current user explicitly requested this blinded model-assisted relevance annotation pass. This authorizes model assistance despite the package original human-only/no-automated-labeling limitation. No external research, additional model API calls, delegation or non-reviewer evidence was used.',
        authorization_concerns=[],
        scope='Only 60 development questions and 2008 pairs in the reviewer package; COMPANY, HR_ONLY and PRIVATE synthetic Veyra evidence was evaluated according to each question role.',
        question_count=60, pair_count=2008, distinct_source_count=181,
        completed_model_judgments=2008, unresolved_relevance_judgments=0,
        relevance_grade_counts=dict(collections.Counter(str(x['relevance_grade']) for x in output)),
        question_issue_count=len(issues),
        question_issue_meaning='Question answerability, applicability, missing inputs or interpretation caveats; source-pair relevance itself was defensibly judged. needs_more_context=false means no additional source context was needed to grade that pair, not that the question has a complete answer.',
        coverage_counts=dict(collections.Counter(x['coverage_status'] for x in coverage)),
        context_note_count=len(context),
        completed_at=now,
        reviewer_input_sha256=input_hashes,
        method='Read reviewer instructions and question order. Review complete distinct passages with their repeated text factored for display, then explicitly assess each assigned question/passage relationship with a manually authored section-grade vector. Assembly only maps those explicit decisions back to opaque IDs, copies template fields, selects verified exact quotes, and audits provenance. No retrieval strategy, score, prior judgment or canonical dataset was consulted.',
        no_canonical_modification=True,
        blank_templates_unchanged=True,
    )
    (OUT / 'annotation_report.json').write_text(json.dumps(summary, indent=2) + '\n', encoding='utf-8')
    assert {name: sha(PACKAGE / name) for name in input_hashes} == input_hashes
    locked = ['model_assisted_judgments.jsonl', 'model_assisted_context_notes.jsonl', 'chunk_coverage_audit.jsonl', 'question_issues.jsonl', 'annotation_report.json', 'assemble_annotations.py']
    (OUT / 'SHA256SUMS.txt').write_text(''.join(f'{sha(OUT / name)}  {name}\n' for name in locked), encoding='utf-8')
    print(json.dumps({key: summary[key] for key in ('annotation_type', 'completed_model_judgments', 'unresolved_relevance_judgments', 'authorization_concerns', 'relevance_grade_counts', 'question_issue_count', 'coverage_counts', 'context_note_count')}, indent=2))


if __name__ == '__main__':
    main()
