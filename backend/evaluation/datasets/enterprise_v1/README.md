# Veyra enterprise corpus

Load manifest.json with app.services.benchmark_dataset.load_dataset. Ingest only its documents list. authoring/ and archive/ are excluded. See docs/rag-benchmark/BENCHMARK_CORPUS.md for limitations and inventory. Rebuild from backend with PYTHONPATH=. python evaluation/datasets/enterprise_v1/build_corpus.py.
