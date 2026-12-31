import io
from hashlib import sha256
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from speech_models import BY_LANGUAGE, LANGUAGE_LABELS, ModelPack, install_model


class SpeechModelTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name)
        model_directory = patch("speech_models.MODEL_DIRECTORY", self.folder / "models")
        model_directory.start()
        self.addCleanup(model_directory.stop)
        self.data = b"example model data"
        self.pack = ModelPack("test.tzf.gz", len(self.data), sha256(self.data).hexdigest(), "fr de")

    def test_catalog_lists_all_language_labels_and_shares_model_packs(self):
        self.assertEqual(LANGUAGE_LABELS.keys(), BY_LANGUAGE.keys())
        self.assertIs(BY_LANGUAGE["fr"], BY_LANGUAGE["de"])
        self.assertIs(BY_LANGUAGE["uk"], BY_LANGUAGE["ru"])

    def test_download_installs_verified_model(self):
        with patch("speech_models.urlopen", return_value=io.BytesIO(self.data)) as fetch:
            install_model(self.pack)
        self.assertTrue(fetch.call_args.args[0].full_url.endswith("/test.tzf.gz"))
        self.assertEqual(self.pack.path.read_bytes(), self.data)

    def test_corrupt_import_keeps_previous_model_and_removes_partial_file(self):
        source = self.folder / "test.tzf.gz"
        source.write_bytes(self.data)
        install_model(self.pack, source)
        source.write_bytes(b"X" * len(self.data))
        with self.assertRaises(ValueError):
            install_model(self.pack, source)
        self.assertEqual(list(self.pack.path.parent.iterdir()), [self.pack.path])
        self.assertEqual(self.pack.path.read_bytes(), self.data)
