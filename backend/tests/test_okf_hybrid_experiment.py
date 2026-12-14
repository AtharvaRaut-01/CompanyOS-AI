from dataclasses import replace
from unittest.mock import Mock
from uuid import UUID

import pytest

from app.services.document_retrieval import RetrievalSource
from app.services.hybrid_okf_experiment import ExperimentConfig, HybridOkfExperiment, OfflineQuery
from app.services.okf_experimental_catalog import DevelopmentCatalog
from app.services.okf_rank_fusion import Dependency, fuse
from app.services.okf_traversal import GraphEvidence, GraphPath, TraversalConfig
from app.services.reciprocal_rank_fusion import reciprocal_rank_fusion
from app.services.retrieval_contracts import RetrievedEvidence, SourcePassage, StrategyRetrievalResult


def original(n, rank):
    cid = UUID(int=n)
    source = RetrievalSource(UUID(int=100), "Synthetic", "synthetic.txt", UUID(int=200),
                             1, cid, n, None, None, None, {})
    passage = SourcePassage(source=source, text=f"Passage {n}")
    return RetrievedEvidence(evidence_id=str(cid), rank=rank, text=passage.text, passages=(passage,))


def dependency(n, rank):
    item = original(n, rank)
    path = GraphPath(1, ("a", "b"), ("REFERENCES",), ("link",), (item.evidence_id,))
    return Dependency(GraphEvidence(item, path, "b"), "seed", (), ("outgoing",))


def test_baseline_identity_including_metadata_and_scores():
    base = StrategyRetrievalResult(strategy_id="control", evidence=(original(1, 1),), metadata={"k": 60})
    result = fuse(base, (), top_k=5, weight="equal")
    assert result.final is base and result.baseline is base
    assert result.paths == result.origins == ()


@pytest.mark.parametrize("weight", ["half", "equal"])
def test_fusion_overlap_retains_all_dependencies_and_uses_rank_only(weight):
    base = StrategyRetrievalResult(strategy_id="control", evidence=tuple(original(i, i) for i in (1, 2, 3)))
    paths = (dependency(3, 1), dependency(5, 2))
    result = fuse(base, paths, top_k=3, weight=weight)
    assert result.final.evidence[0].evidence_id == str(UUID(int=3))
    assert result.paths == paths and len(result.origins) == 4
    assert all(item.score.score_type == "rrf" for item in result.final.evidence)
    assert base.evidence[0].evidence_id == str(UUID(int=1))
    assert all(p.item.evidence.score is None for p in paths)
    if weight == "equal":
        assert result.final.evidence == reciprocal_rank_fusion(
            [base.evidence, [p.item.evidence for p in paths]], top_k=3).evidence
    expected = (0.5 if weight == "half" else 1) / 61
    assert next(o for o in result.origins if o.graph_rank == 1).graph_contribution == expected


def test_below_cutoff_conflicting_provenance_rejected():
    base = StrategyRetrievalResult(strategy_id="control", evidence=(original(1, 1),))
    path = dependency(1, 2)
    item = path.item.evidence
    altered = replace(item, text="altered", passages=(replace(item.passages[0], text="altered"),))
    with pytest.raises(ValueError):
        fuse(base, (dependency(2, 1), replace(path, item=replace(path.item, evidence=altered))),
             top_k=1, weight="half")


@pytest.mark.parametrize("vector", [(), (0.0,) * 768, (float("nan"),) * 768, (True,) * 768])
def test_offline_vector_rejects_malformed_values(vector):
    with pytest.raises(ValueError):
        OfflineQuery("synthetic", vector)


def test_offline_query_is_exact_and_reusable():
    q = OfflineQuery("Alpha", (1.0,) * 768)
    first = q.embed_texts(["Alpha"], document_title="")
    first[0][0] = 0
    assert q.embed_texts(["Alpha"], document_title="")[0][0] == 1
    with pytest.raises(ValueError):
        q.embed_texts(["Other"], document_title="")


@pytest.mark.parametrize("kwargs", [{"seed_passages": True}, {"seed_passages": 6},
                                    {"graph_weight": "tuned"}, {"traversal": None}])
def test_config_rejects_unknown_or_excessive_settings(kwargs):
    with pytest.raises(ValueError):
        ExperimentConfig(**kwargs)


def test_explicit_offline_only_no_public_selector():
    q = OfflineQuery("Alpha", (1.0,) * 768)
    for enabled in (False, 1):
        with pytest.raises(ValueError):
            HybridOkfExperiment(q, None, experimental=enabled)
    with pytest.raises(ValueError):
        HybridOkfExperiment(Mock(), None, experimental=True)
    with pytest.raises(ValueError):
        DevelopmentCatalog((None,) * 257)
    with pytest.raises(ValueError):
        TraversalConfig(semantic=True)
    from app.services.benchmark_runner import BatchConfig
    assert "okf" not in str(BatchConfig.model_fields["strategy"].annotation)
