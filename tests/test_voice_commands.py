import unittest

from preferences import DEFAULT_STOP_PHRASE, before_command, phrase_words


class StopCommandTests(unittest.TestCase):
    def setUp(self):
        self.command = phrase_words(DEFAULT_STOP_PHRASE)

    def test_strips_default_command_and_punctuation(self):
        text = "Текст готов. Закончить диктовку!"
        self.assertEqual(before_command(text, self.command), "Текст готов.")

    def test_accepts_the_recorded_recognition_variant(self):
        self.assertEqual(before_command("Текст готов. Закончик диктовку.", self.command), "Текст готов.")

    def test_rejects_similar_phrases_and_commands_inside_sentences(self):
        for text in ("Закончить разговор.", "Закончик диктовку позже.", "Закончит диктовку."):
            with self.subTest(text=text):
                self.assertIsNone(before_command(text, self.command))

    def test_custom_phrase_requires_the_configured_words(self):
        custom = phrase_words("Остановить запись")
        self.assertEqual(before_command("Текст, остановить запись.", custom), "Текст")
        self.assertIsNone(before_command("Закончить диктовку.", custom))


if __name__ == "__main__":
    unittest.main()
