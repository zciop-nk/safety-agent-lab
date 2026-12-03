import unittest
from pathlib import Path
from unittest.mock import patch
from fresh_pipeline import LocalE5

class FreshPipelineTests(unittest.TestCase):
    def test_missing_model_fails_closed(self):
        with self.assertRaises((OSError,RuntimeError)):
            LocalE5(Path("missing-python"),Path("missing-model"))
