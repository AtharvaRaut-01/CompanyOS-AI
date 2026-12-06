"""Transactional local cache used only by the synthetic benchmark provider."""
import hashlib
import json
import math
from pathlib import Path
import sqlite3
from contextlib import contextmanager


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)


def embedding_config(text, title, model, stage='document'):
    digest = hashlib.sha256(f"title: {title or 'none'} | text: {text}".encode('utf-8')).hexdigest()
    return embedding_config_from_hash(digest, model, stage)


def embedding_config_from_hash(input_sha256, model, stage='document'):
    """Rebuild the same cache key without retaining prepared input text."""
    return dict(input_sha256=input_sha256, provider='gemini', model=model,
                dimensions=768, task_type=None, stage=stage,
                input_format='title-prefix-v1')


def estimate_requests(configs, cache, queries, budget):
    seen = set()
    verified = duplicate = misses = 0
    for config in configs:
        key = canonical(config)
        if key in seen:
            duplicate += 1
        elif cache.get(config) is not None:
            verified += 1
        else:
            misses += 1
        seen.add(key)
    base = misses + queries
    if base > budget:
        raise ValueError('live inputs exceed outbound request budget')
    return dict(document_inputs=len(configs), verified_cache_hits=verified,
                expected_duplicate_hits=duplicate, expected_cache_hits=verified+duplicate,
                expected_cache_misses=misses, uncached_query_inputs=queries,
                base_requests=base, retry_allowance=budget-base, rejected_entries=cache.rejected)


def valid_vector(vector, dimensions):
    return (isinstance(vector, list) and len(vector) == dimensions
            and all(type(x) in (int, float) and math.isfinite(x) for x in vector)
            and any(x != 0 for x in vector))


class EmbeddingCache:
    def __init__(self, path, *, read_only=False):
        self.path = Path(path)
        self.read_only = read_only
        self.hits = self.misses = self.writes = self.rejected = 0
        if read_only:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.execute('CREATE TABLE IF NOT EXISTS embeddings (key TEXT PRIMARY KEY, config TEXT NOT NULL, vector TEXT NOT NULL, checksum TEXT NOT NULL)')

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path.resolve().as_uri()+'?mode=ro', uri=True) if self.read_only else sqlite3.connect(self.path)
        try:
            with db:
                yield db
        finally:
            db.close()

    def get(self, config):
        if self.read_only and not self.path.exists():
            self.misses += 1
            return None
        serialized = canonical(config)
        key = hashlib.sha256(serialized.encode()).hexdigest()
        with self.connect() as db:
            row = db.execute('SELECT config,vector,checksum FROM embeddings WHERE key=?', (key,)).fetchone()
        if row:
            try:
                vector = json.loads(row[1])
                if row[0] == serialized and hashlib.sha256(row[1].encode()).hexdigest() == row[2] and valid_vector(vector, config['dimensions']):
                    self.hits += 1
                    return vector
            except (ValueError, TypeError):
                pass
            self.rejected += 1
        self.misses += 1
        return None

    def put(self, config, vector):
        if self.read_only:
            raise ValueError('read-only benchmark cache')
        if not valid_vector(vector, config['dimensions']):
            raise ValueError('invalid benchmark cache vector')
        serialized, encoded = canonical(config), canonical(vector)
        key = hashlib.sha256(serialized.encode()).hexdigest()
        with self.connect() as db:
            db.execute('INSERT OR REPLACE INTO embeddings VALUES (?,?,?,?)',
                       (key, serialized, encoded, hashlib.sha256(encoded.encode()).hexdigest()))
        self.writes += 1

    def metadata(self):
        return dict(hits=self.hits, misses=self.misses, writes=self.writes, rejected=self.rejected)
