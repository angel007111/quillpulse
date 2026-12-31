import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from localization import set_interface_language, tr
from preferences import before_command, load_settings, phrase_words, save_settings


class LanguageTests(unittest.TestCase):
    def test_existing_russian_commands_survive_migration(self):
        with tempfile.TemporaryDirectory() as folder, patch(
            "preferences.CONFIG", Path(folder) / "settings.json"
        ):
            save_settings({"wake_phrase": "Добавить текст", "stop_phrase": "Вывести текст"})
            settings = load_settings()
            self.assertEqual(settings["ui_language"], "ru")
            self.assertEqual(settings["speech_language"], "ru")
            self.assertEqual(settings["commands"]["ru"]["stop_phrase"], "Вывести текст")
            self.assertEqual(settings["commands"]["en"]["stop_phrase"], "Stop dictation")
            settings["speech_language"] = "en"
            save_settings(settings)
            self.assertEqual(load_settings()["commands"]["ru"]["wake_phrase"], "Добавить текст")

    def test_fresh_configuration_uses_windows_language(self):
        with tempfile.TemporaryDirectory() as folder, patch(
            "preferences.CONFIG", Path(folder) / "settings.json"
        ), patch("preferences.system_language", return_value="en"):
            settings = load_settings()
            self.assertEqual((settings["ui_language"], settings["speech_language"]), ("en", "en"))

    def test_english_stop_phrase_is_removed_from_the_text(self):
        self.assertEqual(
            before_command("This is an example. Stop dictation!", phrase_words("Stop dictation")),
            "This is an example.",
        )

    def test_french_accents_in_stop_command(self):
        self.assertEqual(
            before_command("Bonjour. Arrêter la dictée !", phrase_words("Arrêter la dictée")),
            "Bonjour.",
        )

    def test_localized_messages_keep_custom_words(self):
        self.addCleanup(set_interface_language, "ru")
        set_interface_language("en")
        self.assertEqual(tr("Произнесите «{phrase}».", phrase="Start dictation"), "Say “Start dictation”.")
