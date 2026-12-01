# Developed By Ernest Manamela
"""PCM/WAV helpers for Convi-Flow media handling."""

from __future__ import annotations

import io
import math
import struct
import wave

from .errors import ProviderError


def pcm16_to_wav(pcm: bytes, sample_rate: int) -> bytes:
    """Wrap mono 16-bit little-endian PCM in a WAV container."""
    if sample_rate <= 0:
        raise ProviderError("Sample rate must be positive")
    if len(pcm) % 2 != 0:
        pcm = pcm[:-1]
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(sample_rate)
        output.writeframes(pcm)
    return buffer.getvalue()


def wav_to_pcm16(data: bytes) -> tuple[bytes, int]:
    """Extract mono 16-bit PCM from a WAV file."""
    try:
        with wave.open(io.BytesIO(data), "rb") as source:
            if source.getnchannels() != 1:
                raise ProviderError("Only mono WAV audio is supported")
            if source.getsampwidth() != 2:
                raise ProviderError("Only 16-bit WAV audio is supported")
            sample_rate = source.getframerate()
            pcm = source.readframes(source.getnframes())
    except (wave.Error, EOFError) as exc:
        raise ProviderError("Upstream returned an invalid WAV file") from exc
    return pcm, sample_rate


def resample_pcm16(pcm: bytes, source_rate: int, target_rate: int) -> bytes:
    """Linearly resample mono 16-bit PCM between telephony-friendly rates."""
    if source_rate == target_rate:
        return pcm
    if source_rate <= 0 or target_rate <= 0:
        raise ProviderError("Sample rates must be positive")
    if len(pcm) % 2 != 0:
        pcm = pcm[:-1]
    source_count = len(pcm) // 2
    if source_count == 0:
        return b""
    target_count = max(1, int(source_count * target_rate / source_rate))
    samples = struct.unpack(f"<{source_count}h", pcm)
    output: list[int] = []
    for index in range(target_count):
        position = index * source_rate / target_rate
        left = int(position)
        if left >= source_count - 1:
            output.append(samples[-1])
            continue
        fraction = position - left
        value = samples[left] * (1.0 - fraction) + samples[left + 1] * fraction
        output.append(max(-32768, min(32767, int(round(value)))))
    return struct.pack(f"<{len(output)}h", *output)


def rms_pcm16(pcm: bytes) -> float:
    """Return RMS amplitude for mono 16-bit PCM."""
    if len(pcm) < 2:
        return 0.0
    count = len(pcm) // 2
    samples = struct.unpack(f"<{count}h", pcm[: count * 2])
    if not samples:
        return 0.0
    return math.sqrt(sum(sample * sample for sample in samples) / count)
