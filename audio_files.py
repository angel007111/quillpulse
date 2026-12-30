"""Read a local audio file as a stream of 16 kHz mono PCM."""

from dataclasses import dataclass

import av
from av.error import InvalidDataError
from av.stream import Disposition

from localization import tr
from windows_io import SAMPLE_RATE


AUDIO_EXTENSIONS = (".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg", ".oga", ".opus", ".wma", ".aiff", ".aif")
CHUNK_SIZE = 5 * SAMPLE_RATE * 2


def audio_filter():
    return tr("Аудиофайлы") + " (" + " ".join(f"*{ext}" for ext in AUDIO_EXTENSIONS) + ")"


def refuse_external_input(_name, _flags, _options):
    raise OSError(tr("Аудиофайл ссылается на внешний источник."))


@dataclass
class DecodeStatus:
    skipped_packets: int = 0


def pcm_chunks(path, status=None):
    if path.suffix.casefold() not in AUDIO_EXTENSIONS:
        raise ValueError(tr("Выберите аудиофайл поддерживаемого формата."))

    resampler = av.AudioResampler(format="s16", layout="mono", rate=SAMPLE_RATE)
    buffer = bytearray()
    with path.open("rb") as source, av.open(source, io_open=refuse_external_input) as container:
        if not container.streams.audio or any(
            not stream.disposition & Disposition.attached_pic for stream in container.streams.video
        ):
            raise ValueError(tr("Нужен аудиофайл без видеодорожки."))

        def append(frames):
            for frame in frames:
                # PyAV planes can be padded beyond the number of valid samples.
                buffer.extend(memoryview(frame.planes[0])[:frame.samples * 2])
            while len(buffer) >= CHUNK_SIZE:
                yield bytes(buffer[:CHUNK_SIZE])
                del buffer[:CHUNK_SIZE]

        for packet in container.demux(container.streams.audio[0]):
            try:
                frames = packet.decode()
            except InvalidDataError:
                # MP3 and similar packetized formats can recover at the next packet.
                if status is not None:
                    status.skipped_packets += 1
                continue
            for frame in frames:
                frame.pts = None
                yield from append(resampler.resample(frame))
        yield from append(resampler.resample(None))
    if buffer:
        yield bytes(buffer)
