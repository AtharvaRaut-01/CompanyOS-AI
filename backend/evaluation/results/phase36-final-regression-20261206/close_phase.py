"""Read-only final verification, original test-container restoration and closure docs."""
import collections,datetime,hashlib,importlib.util,json,pathlib,re,subprocess,sys
ROOT=pathlib.Path(__file__).resolve().parents[4];OUT=pathlib.Path(__file__).resolve().parent
def load(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def save(n,v):(OUT/n).write_text(json.dumps(v,indent=2)+'\n',encoding='utf-8')
def run(args):
 p=subprocess.run(args,cwd=ROOT,capture_output=True,timeout=60)
 if p.returncode:raise RuntimeError('verification_failed: '+args[0])
 return p.stdout
def module(name,path):
 s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
def main():
 r=load(OUT/'final-run/test-results.json');assert r['exit_code']==0 and not any(r['guards'].values())
 reports=r['reports'];counts=collections.Counter((v['when'],v['outcome'],v['subtest']) for v in reports)
 totals=dict(collected=r['collected'],passed=counts['call','passed',False],failed=counts['call','failed',False],errors=sum(v['outcome']=='failed' and v['when']!='call' for v in reports),skipped=sum(v['outcome']=='skipped' for v in reports),excluded=0,deselected=0,subtests_passed=counts['call','passed',True],subtests_failed=counts['call','failed',True])
 assert totals['passed']==totals['collected'] and totals['failed']==totals['errors']==totals['skipped']==totals['subtests_failed']==0
 previous=['test_frozen_development_request_plan_is_60_plus_60','test_preparation_failure_preserves_request_counters','test_synthetic_vector_and_hybrid_runs_share_settings_and_artifact_schema']
 coverage={name:[v for v in reports if v['when']=='call' and name in v['nodeid']] for name in previous};assert all(len(v)==1 and v[0]['outcome']=='passed' for v in coverage.values())
 save('previously-excluded-tests.json',coverage)
 before=load(OUT/'preserved_before.json')
 approved={'backend/tests/test_benchmark_runner.py','docs/rag-benchmark/BATCH_RUNNER.md','docs/rag-benchmark/HYBRID_RETRIEVAL.md','docs/rag-benchmark/HYBRID_SECURITY_AUDIT.md','docs/rag-benchmark/SEMANTIC_SNAPSHOT.md'}
 after={p:sha(ROOT/p) for p in before}
 changed={p:dict(before=before[p],after=after[p]) for p in before if before[p]!=after[p]}
 assert {p.replace('\\','/') for p in changed}==approved, 'unexpected_source_or_frozen_artifact_change'
 save('preserved_after.json',after);save('authorized-documentation-and-test-changes.json',changed)
 # Compilation is source-only, including the corrected test.
 paths=[]
 for directory in ('backend/app','backend/tests','backend/evaluation'):
  for p in (ROOT/directory).rglob('*.py'):
   if 'results' in p.parts or '__pycache__' in p.parts:continue
   compile(p.read_bytes(),str(p),'exec');paths.append(str(p.relative_to(ROOT)))
 save('compilation-final.json',dict(status='PASS',exit_code=0,files=len(paths),paths=paths,method='compile(source bytes, path, exec); no imports, execution or bytecode writes'))
 pre=module('phase36preflight',OUT/'preflight.py')
 db=pre.dbstate();assert db==load(OUT/'database-before.json'),'original_test_database_state_changed'
 assert db['schemas']==['public'];save('database-after.json',db)
 owned=run(['docker','ps','-a','--filter','label=companyos.benchmark.owner','--format','{{.ID}} {{.Names}}']).decode().strip();assert not owned
 original=load(OUT/'original-container-state.json')
 if not original['running']:run(['docker','stop',original['id']])
 current=json.loads(run(['docker','inspect',original['id']]))[0];assert current['State']['Running']==original['running']
 save('cleanup.json',dict(status='PASS',logical_database_dump_unchanged=True,schemas=db['schemas'],databases=db['databases'],residual_test_schemas=0,owned_benchmark_containers_remaining=0,original_container_running=original['running'],restored_container_running=current['State']['Running'],application_containers_untouched=True))
 recovery=module('phase36recovery',ROOT/'backend/evaluation/results/phase35-repository-recovery-20261206/repository_preflight.py')
 metadata=recovery.verify();save('repository-recovery-after.json',metadata)
 status=run(['git','status','--porcelain=v1','--untracked-files=no']);(OUT/'git-tracked-after.txt').write_bytes(status)
 staged=run(['git','diff','--cached','--binary']);(OUT/'git-staged-after.bin').write_bytes(staged);assert staged==(OUT/'git-staged-before.bin').read_bytes()
 old=(OUT/'git-tracked-before.txt').read_bytes().splitlines();new=status.splitlines()
 assert {v for v in old if v[:2].find(b'D')>=0}=={v for v in new if v[:2].find(b'D')>=0}
 save('git-status-verification.json',dict(staged_unchanged=True,staged_bytes=len(staged),preexisting_tracked_status_lines=len(old),final_tracked_status_lines=len(new),new_tracked_deletions=0,recognized_line_ending_warnings=metadata['recognized_warnings'],binary_diff_sha256=metadata['raw_diff_sha256'],baseline_binary_diff_sha256=load(OUT/'repository-recovery-before.json')['raw_diff_sha256'],note='Diff may change for the explicitly recorded test and documentation corrections; frozen implementations remain byte-identical.'))
 normalized_before={p.replace('\\','/'):h for p,h in before.items()}
 sec=dict(status='PASS',production_vector_source_unchanged=sha(ROOT/'backend/app/routes/chat.py')==normalized_before['backend/app/routes/chat.py'],frozen_runtime_unchanged=all(after[p]==h for p,h in before.items() if p.replace('\\','/').startswith('backend/app/') or p.replace('\\','/') in ('backend/evaluation/run_benchmark.py','backend/evaluation/evaluate_benchmark.py')),no_actual_heldout_execution_or_scoring=True,guards=r['guards'],diagnostics='Final evidence serialized only; below-top-k union validation covered by security/concurrency tests, no public diagnostics exposed.',production_limitations='Caller transaction ownership, same-user contention during embedding, statement-level READ COMMITTED ranking consistency, immutable-chunk assumption and downstream reauthorization remain documented.')
 assert sec['production_vector_source_unchanged'] and sec['frozen_runtime_unchanged'];save('security-verification.json',sec)
 initial=load(OUT/'test-results.json');ic=collections.Counter((v['when'],v['outcome'],v['subtest']) for v in initial['reports'])
 save('regression-summary.json',dict(status='PASS',final=totals,elapsed_seconds=r['elapsed_seconds'],initial_run=dict(exit_code=initial['exit_code'],passed=ic['call','passed',False],failed=ic['call','failed',False],subtests_passed=ic['call','passed',True],subtests_failed=ic['call','failed',True],note='Initial envelope blocked Windows asyncio loopback socketpair; one stale test expected arbitrary held-out subsets. A reproducibility test also observed tracked edits made during that initial run. All initial logs preserved. Final unfiltered run held tracked inputs fixed.'),runtime_corrections=0,test_corrections=1,envelope_corrections=1))
 doc=ROOT/'docs/rag-benchmark/PHASE_3_COMPLETION.md'
 doc.write_text(f'''# Phase 3 completion — retrieval benchmark platform

6 December 2026. Phase 3.6 **PASS**; overall Phase 3 **PASS within the documented offline/synthetic scope**. No production Hybrid activation or OKF implementation occurred.

## Implemented components

The phase provides typed source-preserving retrieval contracts, exact pgvector cosine control, AND and OR PostgreSQL lexical retrieval, deterministic equal-weight RRF, full candidate-union authorization/revalidation, concurrency/transaction tests, BenchmarkExecutor, isolated batch runner, stable source/chunk provenance, offline metrics/reporting, embedding cache, bounded snapshot preparation, integrity-checked replay, label-free held-out inputs and separately authorized post-lock scoring. Production chat continues to use Simple RAG.

## Final verification

- Full unfiltered backend suite plus nine repository recovery tests: **{totals['passed']} passed, {totals['failed']} failed, {totals['errors']} errors, {totals['skipped']} skipped, 0 excluded, 0 deselected**; **{totals['subtests_passed']} subtests passed**, 0 subtest failures. Final pytest exit 0; duration {r['elapsed_seconds']:.2f} seconds.
- All three earlier focused exclusions now passed: frozen 60+60 development dry-run plan, preparation-failure counter preservation, and synthetic vector/hybrid artifact compatibility. Explicit user authorization permitted read-only mixed-manifest validation; actual held-out retrieval/scoring remained blocked.
- Source-only Python compilation passed for {len(paths)} backend application/test/evaluation files, exit 0. No bytecode execution was used for compilation.
- Final guards recorded zero external connection attempts, unauthorized database connections, actual held-out executions or actual held-out scoring attempts. SDK protocol tests use in-memory transports or client doubles; they make no live model calls.
- Frozen protocol, canonical dataset/judgments, snapshots/cache, historical raw/scored benchmark artifacts and final comparative report retained their hashes. The separate Phase 3.6 checkpoint records all hashes, Git whitespace results and database cleanup.

The initial full run and focused reproductions remain preserved. Its offline envelope incorrectly blocked Windows asyncio's internal loopback socketpair; only that internal operation is now allowed. A legacy selection test expected arbitrary held-out subsets that the frozen protocol correctly rejects; its assertion now verifies fail-closed behavior. One initial reproducibility assertion saw tracked edits during that run; the complete final rerun used stable tracked inputs. These are test/envelope corrections, not retrieval/runtime corrections; no frozen implementation fingerprint changed.

## Canonical conclusions and frozen baselines

| Strategy | Held-out recall@5 | MRR@5 | Mean retrieval ms | Decision |
|---|---:|---:|---:|---|
| exact_pgvector_cosine | 0.961652 | 0.860177 | 3.45 | Production default/control |
| hybrid_vector_lexical_rrf | 0.961652 | 0.882006 | 35.31 | Historical comparator |
| hybrid_vector_lexical_or_rrf_v1 | 0.983776 | 0.913274 | 51.93 | Preferred experimental hybrid |

All 420 final retrieval executions succeeded; all three strategies recorded zero forbidden, inaccessible or unverifiable emitted evidence events. Quality N=113; security/coverage/timing N=140. OR versus vector recall: +2.2124 percentage points, 4 wins / 107 ties / 2 losses. All strategies completely cover 150/156 known question/source pairs; macro gains redistribute coverage. The two ambiguous-question regressions remain visible. SHAKE256 infrastructure, canonical semantic development, exploratory model-assisted development and canonical held-out results remain separate in the [final comparison](FINAL_COMPARATIVE_BENCHMARK_REPORT.md).

Frozen shared semantics are gemini-embedding-2, 768 dimensions, compatible title-prefix formatting, retrieval_only, top-k 5 and one repetition. Both hybrids retain 20 vector / 20 lexical depth, equal weights and RRF k=60. The [protocol](FINAL_EVALUATION_PROTOCOL_v1.0.0.json), readiness compatibility receipt and approved snapshot/raw locks remain authoritative and unmodified. No parameter tuning follows from held-out outcomes.

## Production limitations and technical debt

Production activation requires a separate decision on latency, embedding-time user locks, same-user account/retrieval contention, caller-owned rollback/consumption boundaries, READ COMMITTED statement snapshots and downstream reauthorization. The regression does not establish production throughput or an atomic ranking snapshot. Below-final-k diagnostic identities are not serialized; their safety relies on runtime union validation and tests.

The corpus is small, fictional and TXT-only; canonical judgments are sparse and incompletely independently reviewed. The 2,008 model-assisted development judgments and 208-item optional adjudication queue remain pending human adjudication. Single-repetition, fixed-order snapshot timings omit network embedding, setup and generation. The embedding-model alias is mutable; stored vectors are checksum-pinned. Candidate recall/nDCG, formal fact/essential-source coverage and generated-answer quality remain undefined or unmeasured. Comprehensive human review, larger/diverse untouched data, production contention/load evaluation and future transaction integration remain debt; no significance claim is made.

## Reusable infrastructure and next phase

Phase 4 can reuse source-preserving contracts, authorization predicates, deterministic fusion/control strategies, synthetic fixture factories, isolated PostgreSQL harness, snapshot/cache integrity checks, raw locks and metric definitions where compatible. Compare future OKF with these frozen historical baselines without silently changing corpus, embeddings, security semantics or judgment denominators. Obtain a new protocol and independently reserved evaluation data when compatibility or confirmatory goals require it.

**The scored held-out set is no longer untouched. It must not be used for OKF development, feature selection or parameter optimization.** Develop using authorized development data; do not optimize against its held-out questions or outcomes. Phase 4 — OKF is ready for separate planning/authorization; this closure does not start implementation, authorize more held-out runs or activate Hybrid in production.

## Recoverable evidence

Logs and checkpoint: `backend/evaluation/results/phase36-final-regression-20261206/`. Final complete test output: `final-run/regression.log`, `final-run/regression.xml`, `final-run/test-results.json`. Initial failures: top-level `regression.log` and `test-results.json`; focused diagnosis: `diagnosis/` and `diagnosis-corrected/`. Preservation manifests, compilation, previous exclusions, security checks, database snapshots, Git diagnostics and `CHECKPOINT.json` make this phase recoverable. No commits, pushes, dependencies, migrations or unrelated cleanup occurred.
''',encoding='utf-8')
 save('closure-data.json',dict(status='PASS',totals=totals,completion_document_sha256=sha(doc),preserved_files=len(before),intentional_changes=changed))
 print(json.dumps(dict(status='PASS',totals=totals,source_files=len(paths),completion_document=str(doc.relative_to(ROOT)))))
if __name__=='__main__':main()
