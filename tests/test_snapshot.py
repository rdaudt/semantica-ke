import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np

from semantica_ke.snapshot import build_run, load_snapshot


class SnapshotTest(unittest.TestCase):
    def test_reviewed_graph_and_vector_artifacts_round_trip(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            text = "The employer must record checks."
            document = {
                "url": "https://www.worksafebc.com/en/ohs-regulation/part-04",
                "chunks": [{"heading": "4.21 Checks", "text": text, "chunk_id": "one"}],
            }
            candidate = {
                "chunk_id": "one", "status": "needs_review",
                "candidate": {
                    "source_role": "regulation", "modality": "obligation",
                    "evidence": text, "conditions": [], "exceptions": [],
                    "relations": [{
                        "subject_type": "Statement", "subject": "Record checks",
                        "predicate": "hasActor",
                        "object_type": "WorkplaceRole", "object": "employer",
                    }],
                },
            }
            (root / "documents.jsonl").write_text(json.dumps(document), encoding="utf-8")
            (root / "crawl-ledger.jsonl").write_text("{}", encoding="utf-8")
            facts = root / "development.jsonl"
            facts.write_text(json.dumps(candidate), encoding="utf-8")
            review = root / "review.json"
            review.write_text(json.dumps({
                "reviewer": "fixture",
                "source_checksums": {facts.name: hashlib.sha256(facts.read_bytes()).hexdigest()},
                "decisions": {f"{facts.name}:1": {"status": "approved", "reason": "Source matches"}},
            }), encoding="utf-8")
            run = root / "run"
            build_run(run, root, review, lambda texts: [[1, 0] for _ in texts], model="fixture")
            kb = run / "knowledge-base"
            manifest, graph, vectors = load_snapshot(kb)
            self.assertEqual(manifest["embedding_dimension"], 2)
            self.assertEqual(len(graph.nodes), 2)
            hit, = vectors.search_vectors(np.array([1, 0], dtype=np.float32), k=1)
            self.assertEqual(hit["metadata"]["chunk_id"], "one")
            self.assertEqual(len(hit["metadata"]["statement_ids"]), 1)
            (kb / "chunks.json").write_text("[]", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Invalid snapshot artifact"):
                load_snapshot(kb)
