from contextlib import nullcontext
import tempfile
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from av import AudioFrame
from av.error import FFmpegError, InvalidDataError

from audio_files import DecodeStatus, pcm_chunks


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

    def test_bad_packet_does_not_discard_preceding_or_following_audio(self):
        frame = AudioFrame(format="s16", layout="mono", samples=1600)
        frame.sample_rate = 16000
        frame.planes[0].update(bytes(frame.planes[0].buffer_size))

        def malformed_packet():
            raise InvalidDataError(1, "damaged audio packet")

        audio_stream = object()
        good_packet = SimpleNamespace(decode=lambda: [frame])
        broken_packet = SimpleNamespace(decode=malformed_packet)
        container = SimpleNamespace(
            streams=SimpleNamespace(audio=[audio_stream], video=[]),
            demux=lambda _stream: (good_packet, broken_packet, good_packet),
        )
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sample.mp3"
            path.touch()
            status = DecodeStatus()
            with patch("audio_files.av.open", return_value=nullcontext(container)):
                self.assertEqual(sum(map(len, pcm_chunks(path, status))), 6400)
            self.assertEqual(status.skipped_packets, 1)
