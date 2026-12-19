import hashlib
import unittest
from evaluation.benchmark_integrity import recorded_source_text


class RecoveryTests(unittest.TestCase):
    def test_original_text_can_be_recovered(self):
        text = 'Judgment source ' * 200
        data = {'_source_file': 'Uploads/original.pdf', 'retrieved_chunks': [{'text': text, 'source': 'Uploads/original.pdf', 'chunk_id': hashlib.md5(text[:1000].strip().encode()).hexdigest()}]}
        self.assertEqual(recorded_source_text(data), text)
        data['retrieved_chunks'][0]['text'] = 'different ' + text
        self.assertIsNone(recorded_source_text(data))

    def test_generated_output_is_not_a_source(self):
        self.assertIsNone(recorded_source_text({'Facts of the Case': 'generated facts'}))
