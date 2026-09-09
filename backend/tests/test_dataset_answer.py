import tempfile
import unittest
from pathlib import Path
from app.services.tinyllava_data import inspect_dataset

class AnswerFieldDatasetTests(unittest.TestCase):
    def test_prompt_answer_records_are_normalized(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'data.jsonl'
            path.write_text('{"prompt":"ping","answer":"pong"}', encoding='utf-8')
            samples = inspect_dataset(path)
            self.assertEqual(samples[0]['conversations'], [
                {'from': 'human', 'value': 'ping'},
                {'from': 'gpt', 'value': 'pong'},
            ])

    def test_empty_answer_is_still_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'data.jsonl'
            path.write_text('{"prompt":"ping","answer":""}', encoding='utf-8')
            with self.assertRaises(ValueError):
                inspect_dataset(path)
