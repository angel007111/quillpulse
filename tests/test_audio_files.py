import tempfile
import unittest
import wave
from pathlib import Path

from av.error import FFmpegError

from audio_files import pcm_chunks


class AudioFileTests(unittest.TestCase):
    def test_resamples_stereo_and_yields_bounded_chunks(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sample.WAV"
            with wave.open(str(path), "wb") as stream:
                stream.setnchannels(2)
                stream.setsampwidth(2)
                stream.setframerate(48000)
                stream.writeframes(bytes(6 * 48000 * 4))

            chunks = list(pcm_chunks(path))
            self.assertEqual(list(map(len, chunks)), [160000, 32000])

    def test_rejects_non_audio_files(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sample.txt"
            path.write_text("test", encoding="utf-8")
            with self.assertRaises(ValueError):
                list(pcm_chunks(path))
            renamed = path.rename(path.with_suffix(".mp3"))
            with self.assertRaises(FFmpegError):
                list(pcm_chunks(renamed))
