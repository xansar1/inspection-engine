import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "ml-engine" / "src"))

from knowledge_engine import InspectionKnowledgeEngine


class TestInspectionKnowledgeEngine(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.engine = InspectionKnowledgeEngine()

    def test_all_260_checkpoints_load(self):
        for number in range(1, 261):
            result = self.engine.get_guidance(number)
            self.assertIsNotNone(result)
            self.assertEqual(result["checkpoint_no"], number)

    def test_invalid_checkpoint_returns_none(self):
        self.assertIsNone(self.engine.get_checkpoint(999))

    def test_brake_search_ranking(self):
        results = self.engine.search("brake lever", limit=5)
        self.assertTrue(results)
        self.assertIn("Brake Lever", results[0]["name"])

    def test_source_register_loads(self):
        sources = self.engine.list_sources()
        self.assertTrue(sources)
        self.assertEqual(len(sources), 70)

    def test_cp23_legal_threshold(self):
        result = self.engine.get_guidance(23)
        thresholds = result["technical_thresholds"]
        self.assertTrue(any(
            item["value"] == 0.8 and item["unit"] == "mm"
            for item in thresholds
        ))


if __name__ == "__main__":
    unittest.main()
