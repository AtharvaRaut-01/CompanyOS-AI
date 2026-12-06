"""Rebuild fictional TXT corpus and authoring metadata; never contacts a database."""
from __future__ import annotations
import hashlib
import json
from pathlib import Path
from app.services.benchmark_dataset import DatasetManifest, dataset_fingerprint, load_dataset
from app.services.document_extraction import extract_document

ROOT = Path(__file__).resolve().parent
DEPENDENCIES = {
    'handbook':'access','leave':'attendance','attendance':'remote','compensation':'budgets',
    'performance':'compensation','onboarding':'credentials','architecture':'catalog','api':'architecture',
    'incident':'continuity','deployment':'incident','catalog':'organization','troubleshooting':'api',
    'expenses':'travel','travel':'expenses','procurement':'vendors','vendors':'classification',
    'budgets':'procurement','access':'classification','security-response':'incident',
    'classification':'access','credentials':'security-response','compliance':'classification',
    'facilities':'continuity','remote':'access','continuity':'incident','support':'catalog',
    'strategy':'quarterly','organization':'catalog','quarterly':'budgets','restructuring':'organization',
}
# Each row contains six independently meaningful policy decisions.
INVENTORY = [
('handbook','Employee handbook','HR-101','People','COMPANY','Conduct complaints go to the People duty officer within two business days|Equipment must be returned within three business days of departure|Employees disclose outside paid work before accepting it|Managers cannot approve their own conduct complaint outcome|Workplace adjustments are reviewed within ten business days|Retaliation concerns bypass the reporting manager'),
('leave','Leave policy','HR-102','People','COMPANY','Full time staff receive 22 annual leave days from 1 April 2028|Part time entitlement is prorated by contracted weekly hours divided by 40|Requests exceeding five consecutive days need ten business days notice|Emergency care leave permits notice on the next business day|No more than five unused days carry into the next leave year|Probation does not suspend monthly leave accrual'),
('attendance','Attendance policy','HR-103','People','COMPANY','Core collaboration hours are 11:00 to 15:00 office local time|Unexpected absence must be reported before the first scheduled meeting|Time corrections require employee confirmation within seven days|On call response time is tracked separately from office attendance|Field technicians may use a recorded asynchronous handover|Repeated lateness is reviewed after three events in thirty days'),
('compensation','Compensation administration','HR-104','People','HR_ONLY','Band C engineering roles have a fictional annual range of 62000 to 84000 credits|Salary changes require People and Finance approval|Off cycle adjustments above eight percent require executive approval|Managers receive band guidance without individual colleague salaries|Payroll corrections close on the twentieth calendar day|Temporary duty allowances expire after ninety days unless renewed'),
('performance','Performance calibration','HR-105','People','HR_ONLY','Calibration uses evidence from the preceding six calendar months|Ratings require two documented work examples|Protected leave must not reduce an impact rating|Managers submit calibration packets by 15 September 2028|Employees may appeal within ten business days|Promotion evidence requires sustained scope across two review cycles'),
('onboarding','Employee onboarding guide','HR-106','People','COMPANY','New hires complete identity checks before account activation|Managers request a standard laptop five business days before arrival|Training on classification is due within ten business days|Production access is never included in the default starter bundle|Buddies schedule a check in on days two and ten|People closes onboarding only after the manager confirms role scope'),
('architecture','Platform architecture guide','ENG-201','Engineering','COMPANY','Lumen Gateway authenticates device telemetry before routing|Tern Queue retains unacknowledged events for seventy two hours|Atlas Store is authoritative for accepted device registrations|Reef Cache may serve stale inventory for at most sixty seconds|A request correlation identifier passes through every service hop|Architecture changes affecting retention require Security review'),
('api','Device registration API','ENG-202','Engineering','COMPANY','POST /v2/devices requires a unique client request identifier|Error REG-409 means a device serial already exists|Error REG-429 means the caller exceeded sixty requests per minute|A successful registration returns status 201 and a registration reference|Pagination returns at most one hundred device records per page|Deleting a registration requires a second authorized confirmation'),
('incident','Service incident runbook','ENG-203','Engineering','COMPANY','SEV-1 means total customer telemetry ingestion failure|The incident commander is assigned within ten minutes|Lumen health is checked before restarting Tern consumers|Queue replay begins only after Atlas reconciliation completes|Customer updates are issued every thirty minutes during SEV-1|A blameless review is due within five business days'),
('deployment','Deployment policy','ENG-204','Engineering','COMPANY','Production changes run Tuesday through Thursday from 09:00 to 16:00 UTC|Two reviewers approve changes affecting device registration|Canary traffic starts at five percent for fifteen minutes|Rollback begins if registration errors exceed two percent for five minutes|Emergency releases need an incident reference and a retrospective review|Database schema changes use an expand then contract sequence'),
('catalog','Internal service catalog','ENG-205','Engineering','COMPANY','LUM-17 identifies Lumen Gateway owned by Edge Systems|LUM-71 identifies the Learning Upload Module owned by People Operations|TERN-04 identifies the telemetry queue owned by Platform Reliability|ATLAS-02 identifies the registration store owned by Data Systems|REEF-08 identifies the inventory cache owned by Edge Systems|CAT-201 catalog entries require a named backup owner'),
('troubleshooting','Technical troubleshooting guide','ENG-206','Engineering','COMPANY','LUM-E17 indicates an expired device enrollment certificate|LUM-E71 indicates an unsupported learning attachment format|Queue lag above twelve minutes triggers consumer health inspection|A cache miss is retried once against Atlas before escalation|Clock skew exceeding ninety seconds prevents signed device registration|Operators capture correlation references before rotating a failing instance'),
('expenses','Expense policy','FIN-301','Finance','COMPANY','Claims must be submitted within thirty calendar days of purchase|Purchases above 120 credits require an itemized receipt|Alcohol is not reimbursable even when included on a meal receipt|Managers may approve claims up to 500 credits|Finance reviews claims above 500 credits|A lost receipt declaration is limited to two claims per quarter'),
('travel','Travel reimbursement guide','FIN-302','Finance','COMPANY','Domestic lodging is capped at 140 credits per night|Rail travel uses standard class unless accessibility requires otherwise|Meal reimbursement is capped at 45 credits per travel day|A trip longer than seven nights needs department head approval|Emergency incident travel may be approved after departure within two days|Personal extensions must be separated from business booking costs'),
('procurement','Procurement policy','FIN-303','Finance','COMPANY','Orders above 3000 credits require two comparable quotations|Orders above 15000 credits require a procurement review board|Software handling HR_ONLY material requires a classification review|Purchase splitting to avoid approval thresholds is prohibited|Receiving staff confirm quantities before invoice authorization|Renewal requests begin forty five days before contract expiry'),
('vendors','Vendor assurance procedure','FIN-304','Finance','HR_ONLY','Vendor assurance dossiers are restricted to HR and administrators|New payroll vendors require a Security questionnaire and Finance review|High risk suppliers are reassessed every six months|A material ownership change triggers reassessment within thirty days|Procurement records the designated supplier incident contact|Supplier removal requires evidence of returned or deleted restricted data'),
('budgets','Department budget controls','FIN-305','Finance','HR_ONLY','The Engineering training allocation for Q2 2028 is 48000 credits|The People training allocation for Q2 2028 is 12000 credits|Transfers above 5000 credits require both department heads|Forecasts distinguish committed orders from paid invoices|Unspent training funds do not automatically transfer between departments|Finance freezes the quarterly forecast on the last business day'),
('access','Access control policy','SEC-401','Security','COMPANY','Employee accounts can read COMPANY documents only|HR accounts can read COMPANY and HR_ONLY documents|Administrator accounts can read COMPANY HR_ONLY and PRIVATE documents|Document ownership does not override classification restrictions|Temporary privileged access expires after eight hours|Access reviews occur every ninety calendar days'),
('security-response','Security incident response','SEC-402','Security','COMPANY','Suspected credential exposure is reported immediately to Security Operations|Service incidents with no suspected compromise remain under ENG-203|Security containment takes priority over routine deployment windows|Evidence copies retain original timestamps and a custody record|Only the designated spokesperson releases external incident statements|Containment closure requires confirmation that revoked access remains disabled'),
('classification','Data classification standard','SEC-403','Security','COMPANY','COMPANY material is available to all authenticated staff roles|HR_ONLY material is limited to HR and administrator roles|PRIVATE material is available only to administrators|Aggregated public announcements need separate release approval|Derived summaries inherit the most restrictive contributing classification|Classification changes require an owner reason and an audit entry'),
('credentials','Password and credential policy','SEC-404','Security','COMPANY','Staff passwords require at least fourteen characters|Service credentials must be stored in an approved secret store|Runbooks contain credential references rather than secret values|Suspected exposure requires immediate credential rotation|Recovery approvals require two authorized administrators|Shared interactive staff accounts are prohibited'),
('compliance','Evidence retention requirements','SEC-405','Security','HR_ONLY','Restricted audit evidence is retained for eighteen months|Evidence export requests identify purpose recipient and retention date|Quarterly access reviews require a signed reviewer record|Legal preservation requests suspend routine deletion for named records|Assurance findings require an owner and a due date|Closed findings retain the remediation verification result'),
('facilities','Office facilities guide','OPS-501','Operations','COMPANY','The fictional North Quay office opens from 07:00 to 20:00 on weekdays|Visitors need a named host and temporary badge|Laboratory access requires a completed equipment induction|Facilities acknowledges urgent water leaks within fifteen minutes|Emergency exits must remain clear during delivery work|Meeting room reservations expire after fifteen minutes of no attendance'),
('remote','Remote work policy','OPS-502','Operations','COMPANY','Regular remote work requires an agreed location and working schedule|Public wireless networks require the managed secure connection|Remote equipment faults use the normal support queue|Cross border remote work requires People review twenty business days ahead|Managers may request an onsite planning day with five days notice|Accessibility adjustments can override standard onsite planning frequency'),
('continuity','Business continuity plan','OPS-503','Operations','COMPANY','Customer registration recovery time objective is four hours|Telemetry recovery point objective is fifteen minutes|Continuity exercises occur twice per calendar year|A continuity coordinator records each recovery decision|Alternate workspace activation follows a four hour office closure forecast|Restored services require a sample registration and queue reconciliation'),
('support','Internal support directory','OPS-504','Operations','COMPANY','People Desk handles leave eligibility and onboarding questions|Platform Duty handles Lumen and Tern operational failures|Finance Desk handles rejected claims and invoice matching|Security Operations handles suspected compromise and classification questions|Facilities Desk handles office badges and building faults|SUP-17 identifies a service request while SUP-71 identifies a safety report'),
('strategy','Company strategy brief','EXE-601','Executive','PRIVATE','The 2028 strategy prioritizes fleet reliability before geographic expansion|A new regional launch requires three months of stable registration availability|Investment proposals include a customer impact measure and exit criterion|Executive reviews consider reliability and cash resilience together|Quarterly strategy changes require a recorded board decision|Speculative acquisition ideas are not authorized operating commitments'),
('organization','Organizational structure','EXE-602','Executive','COMPANY','The chief executive oversees Engineering People Finance Security and Operations|Edge Systems and Data Systems report to the engineering director|Platform Reliability owns incident coordination across engineering services|The security lead has an independent escalation path to the chief executive|People Operations owns employee policy interpretation|Department heads appoint a deputy for absence coverage'),
('quarterly','Quarterly performance review','EXE-603','Executive','PRIVATE','Q1 2028 registration availability was 99.91 percent|Q1 2028 telemetry delay exceeded twelve minutes on four occasions|Q1 2028 recognized fictional revenue was 2.4 million credits|Quarterly operating variance was six percent above plan|The executive reliability target for Q2 is 99.95 percent|Revenue figures are management estimates until Finance closes the quarter'),
('restructuring','Restructuring scenario plan','EXE-604','Executive','PRIVATE','Scenario Cedar proposes moving Reef ownership to Data Systems on 1 July 2028|Scenario Cedar is unapproved and does not change current service ownership|People review must precede individual role change discussions|The implementation decision is scheduled for 20 June 2028|Only administrators can read the unreleased scenario assumptions|The contingency preserves Platform Reliability incident command during transition'),
]

def build():
    docs=[]; sources=[]; facts=[]; checksums={}
    inventory = {row[0]:row for row in INVENTORY}
    for index,(key,title,policy,owner,visibility,decisions) in enumerate(INVENTORY):
        if key == 'onboarding':
            visibility = 'HR_ONLY'
            title = 'Employee onboarding provisioning guide'
        if key == 'organization':
            visibility = 'PRIVATE'
        related=DEPENDENCIES[key]
        related_policy=inventory[related][2]
        paragraphs=[]
        for number,statement in enumerate(decisions.split('|'),1):
            text=(f'{statement}. This requirement belongs to {policy}, section {number}, version 2, '
                  f'effective 1 April 2028 at Veyra Circuit Systems. {owner} is accountable for interpreting this section. '
                  f'The person starting the request records the affected activity, the requested date, and the reason this rule applies. '
                  f'A request is not complete merely because a discussion took place. The responsible reviewer checks the recorded circumstances '
                  f'against the decision above and identifies any prerequisite that remains outstanding. '
                  f'When the activity also falls within {related_policy}, the requester must read that document separately. '
                  f'This cross reference establishes a coordination requirement and does not transfer approval authority.\n\n'
                  f'For section {number}, the intake record uses reference {policy}-R{number:02d}. '
                  f'It contains a short description of the intended outcome, the responsible team, the applicable policy version, '
                  f'and a link to the underlying request. The reviewer records whether the case satisfies the stated requirement, '
                  f'whether additional evidence is needed, or whether the request must be declined. '
                  f'An unanswered request is pending rather than approved. Where a decision depends on a numerical limit or deadline, '
                  f'the calculation and its units are retained with the record so another reviewer can reproduce it. '
                  f'A calendar day includes weekends; a business day excludes the office weekend and published closure days.\n\n'
                  f'The exception route for {policy}-R{number:02d} begins with a written explanation of why the normal rule cannot be followed. '
                  f'The {owner} duty reviewer evaluates the effect on affected staff, service continuity, and records access. '
                  f'The requester cannot approve an exception to their own request. An exception has a defined end date, '
                  f'a named approver, and a compensating action; it does not amend the published policy for other cases. '
                  f'If the request would reveal restricted material to an unauthorized role, it is declined and redirected '
                  f'to an authorized reviewer without copying the restricted passage into the ordinary support conversation.\n\n'
                  f'Closure of {policy}-R{number:02d} requires evidence that the agreed action happened. '
                  f'The operator records the completion date and any unresolved dependency. If verification fails, the record remains open '
                  f'and the reviewer identifies the next action instead of repeating the original approval. '
                  f'The department reviews a sample of closed records each quarter for missing rationale, incorrect version references, '
                  f'and approvals entered after the action without an emergency justification. Findings are assigned to a named role '
                  f'with a corrective due date. The sample is a control check and must not be treated as a new entitlement or service promise.')
            # Keep the rule and the actionable intake record, without repeating
            # exception and audit boilerplate in all 180 sections.
            rule, intake, *_ = text.split('\n\n')
            intake = '. '.join(intake.split('. ')[:3]) + '.'
            paragraphs.append(rule + '\n\n' + intake)
        header=f'Veyra Circuit Systems\n{title}\nPolicy {policy} version 2\nEffective 1 April 2028\nClassification {visibility}\nOwner {owner}\nFictional benchmark material\n'
        body=header+'\n\n'.join(f'SECTION {n} - Decision and procedure\n\n{p}' for n,p in enumerate(paragraphs,1))+'\n'
        if key == 'expenses':
            body += ('\nExpense decision table\n'
                     'Condition | Required action | Authority\n'
                     'Purchase above 120 credits | Attach itemized receipt | Claimant\n'
                     'Claim up to 500 credits | Obtain manager approval | Manager\n'
                     'Claim above 500 credits | Route to Finance review | Finance\n'
                     'Alcohol on a meal receipt | Exclude alcohol amount | Claimant\n')
        path=f'documents/{key}.txt'; target=ROOT/path; target.parent.mkdir(parents=True,exist_ok=True)
        target.write_bytes(body.encode())
        digest=hashlib.sha256(target.read_bytes()).hexdigest(); checksums[path]=digest
        docs.append(dict(document_id=key,title=title,path=path,format='txt',version='2',visibility=visibility,content_sha256=digest))
        extraction=extract_document(target,'txt'); assert extraction.status=='complete'
        for n,(paragraph,statement) in enumerate(zip(paragraphs,decisions.split('|')),1):
            # Annotate each decision plus its complete intake procedure, independent of chunking.
            passage=paragraph.split('\n\n')[0]+'\n\n'+paragraph.split('\n\n')[1]
            if key in {'handbook','architecture'} and n == 1:
                passage='\n\n'.join(f'SECTION {j} - Decision and procedure\n\n{p}' for j,p in enumerate(paragraphs[:4],1))
            assert passage in extraction.text
            sid=f'{key}-s{n:02d}'
            sources.append(dict(source_id=sid,document_id=key,document_version='2',text=passage,
                                location={'section':n,'heading':'Decision and procedure'},provenance='synthetic'))
            facts.append(dict(fact_id=f'fact-{key}-{n:02d}',statement=statement,document_id=key,document_version='2',
                              source_ids=[sid],applicability=f'{policy} section {n}; see recorded case conditions',
                              effective_date='2028-04-01',relationships=[related],intentional_conflict=None))
    questions=[]
    for qid,split,doc in [('validation-dev','development','leave'),('validation-test','test','api')]:
        source=next(s for s in sources if s['document_id']==doc)
        questions.append(dict(question_id=qid,text=f'Validation only: state the first rule of {doc}.',category='direct_fact',
                              split=split,role='employee',answerability='answerable',expected_answer=source['text'].split('. This requirement')[0]+'.',
                              relevant_source_ids=[source['source_id']],forbidden_source_ids=[],relevance={source['source_id']:3},
                              notes='Schema loading case only; excluded from future scored evaluation.'))
    manifest=dict(schema_version=1,dataset_id='veyra-enterprise',dataset_version='1.0.0',description='Fictional enterprise corpus; two schema validation questions only.',
                  corpus_metadata=dict(origin='synthetic',language='en',description='Veyra Circuit Systems policy and operational corpus'),
                  source_file_checksums=checksums,fingerprint='0'*64,splits={'development':['validation-dev'],'test':['validation-test']},
                  documents=docs,sources=sources,questions=questions)
    manifest['fingerprint']=dataset_fingerprint(DatasetManifest.model_validate(manifest))
    (ROOT/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n',encoding='utf-8')
    authoring=ROOT/'authoring'; authoring.mkdir(exist_ok=True)
    (authoring/'facts.json').write_text(json.dumps({'ingest':False,'facts':facts},indent=2)+'\n',encoding='utf-8')
    archive=ROOT/'archive'; archive.mkdir(exist_ok=True)
    (archive/'leave-v1.txt').write_bytes(b'Veyra Circuit Systems\nHR-102 version 1\nHistorical only: effective 1 April 2027 through 31 March 2028.\nFull time staff receive 20 annual leave days. Superseded by HR-102 version 2 from 1 April 2028.\n')
    (authoring/'lifecycle.json').write_text(json.dumps({
        'ingest':False,
        'historical':[{'path':'archive/leave-v1.txt','document_id':'leave','version':'1','status':'superseded','active_replacement':'leave','effective_to':'2028-03-31','sha256':hashlib.sha256((archive/'leave-v1.txt').read_bytes()).hexdigest()}],
        'intentional_tensions':[
            {'sources':['catalog-s05','restructuring-s01','restructuring-s02'],'interpretation':'Reef is currently owned by Edge Systems; Cedar proposes a future move but is unapproved.'},
            {'sources':['deployment-s01','security-response-s03'],'interpretation':'Security containment explicitly takes priority over the normal deployment window.'},
            {'sources':['leave-s01'],'historical_path':'archive/leave-v1.txt','interpretation':'22 days is current; 20 days is historical and excluded from active corpus.'}
        ]},indent=2)+'\n',encoding='utf-8')
    load_dataset(ROOT/'manifest.json')
    print('documents',len(docs),'sources',len(sources),'words',sum(len((ROOT/d['path']).read_text().split()) for d in docs),'fingerprint',manifest['fingerprint'])

if __name__=='__main__': build()
