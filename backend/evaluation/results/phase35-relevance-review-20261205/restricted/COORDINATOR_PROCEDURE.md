# Coordinator procedure — keep separate from the blind annotation packet

Release only the reviewer directory to the approved reviewer. Authorization is
based on the user's explicit reviewer attestation; no external identity check
was performed. The restricted directory is a procedural coordinator boundary,
not an operating-system access boundary. It contains original labels and
retrieval associations and must remain unopened during the blind pass. Because
the reviewer is the project developer, true external independence is not claimed.

1. Record package fingerprint, reviewer authorization, review start time and any
   prior exposure to results. Preserve the supplied blank templates. Make a
   separate working copy for each authorized reviewer and hash the starting copy.
2. Complete the first pass using only reviewer materials. Grade every pooled
   source pair by its original question role and version; do not use strategy
   origin or earlier grades as evidence. Escalate access/mapping/context issues
   separately from relevance. Any missing context must be checked for the
   question's role before release and added uniformly to all review copies.
3. Lock and hash the first-pass judgments. Then collect an additional separately
   conducted, authorized review if independent agreement is required. This
   checkpoint has not appointed a second reviewer or conducted any annotation.
4. After blind passes are locked, compare disagreements and only then release
   existing_labels.json for discrepancy review. Use source text, version,
   applicability and quoted support for adjudication; do not vote or select a
   label because it favors a retrieval strategy. Preserve every initial decision,
   reviewer identity, rationale, assistance disclosure and adjudication history.
5. Resolve authorization/mapping failures before relevance scoring. Investigate
   any proposed support outside current annotations using original permitted
   source text and exact boundaries. Formal new source annotations or changes
   to question answerability require explicit dataset revision approval.
6. Save accepted changes as a proposed development-only revision with old/new
   judgments, rationale and provenance. Do not run the canonical authoring
   generator: it would overwrite review work. This checkpoint grants no approval
   to change canonical labels. Preserve the original dataset and all results.
7. A later approved revision must receive a new dataset version/fingerprint.
   Apply the same adjudicated source map and grades to every saved strategy
   result. Validate schema, permission rules, source coverage and artifact bindings
   before re-evaluating. Existing evaluator artifacts reject a changed dataset
   fingerprint, so do not simply edit a run.json fingerprint to force acceptance.
   Plan an explicit traceable re-evaluation migration/adapter or matched reruns,
   subject to separate authorization and snapshot compatibility validation.
8. Keep frozen metric definitions, undefined handling, original top-k and all
   failures. Report original and revised metrics separately, including judgment
   coverage and common denominators. Do not treat candidate recall/nDCG, fact
   coverage or generated-answer correctness as newly available merely because
   source labels improved. Freeze no preferred configuration until review and
   protocol decisions are approved. Held-out data remains sealed.

The source pool includes the retrieved chunk union and all known positives.
It also includes all permitted source annotations from those same documents
as neutral context. Otherwise an unlinked source could reveal that it was
added because of an existing positive label. The inclusion reason exists only
in identity_and_strategy_mapping.json. Context source expansion is identical
for every strategy and is not a relevance assignment.
