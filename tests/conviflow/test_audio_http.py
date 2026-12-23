# Developed By Ernest Manamela
"""PCM helper and HTTP utility tests."""

from __future__ import annotations

import struct
import unittest
from unittest.mock import patch

from conviflow.audio import pcm16_to_wav, resample_pcm16, rms_pcm16, wav_to_pcm16
from conviflow.errors import ProviderError
from conviflow.http import HttpResponse, UrllibHttpClient, append_query, json_response, redact_url


class AudioHelpersTests(unittest.TestCase):
    def test_pcm_wav_round_trip_trims_odd_byte(self) -> None:
        pcm = struct.pack("<5h", 0, 100, -100, 1000, -1000)
        wav = pcm16_to_wav(pcm + b"\xff", 16000)
        recovered, sample_rate = wav_to_pcm16(wav)
        self.assertEqual(recovered, pcm)
        self.assertEqual(sample_rate, 16000)

    def test_wav_helpers_reject_unsupported_formats(self) -> None:
        with self.assertRaisesRegex(ProviderError, "positive"):
            pcm16_to_wav(b"\x00\x00", 0)
        with self.assertRaisesRegex(ProviderError, "invalid WAV"):
            wav_to_pcm16(b"not a wav")

    def test_resample_changes_sample_count_and_clamps_values(self) -> None:
        pcm = struct.pack("<4h", -1000, 0, 1000, 32767)
        upsampled = resample_pcm16(pcm, 8000, 16000)
        self.assertEqual(len(upsampled), 16)
        samples = struct.unpack("<8h", upsampled)
        self.assertEqual(samples[0], -1000)
        self.assertEqual(samples[-1], 32767)
        self.assertEqual(resample_pcm16(pcm, 16000, 16000), pcm)
        self.assertEqual(resample_pcm16(b"\x01", 8000, 16000), b"")

    def test_rms_reports_silence_and_tone(self) -> None:
        self.assertEqual(rms_pcm16(b""), 0.0)
        self.assertEqual(rms_pcm16(b"\x00\x00\x00\x00"), 0.0)
        self.assertGreater(rms_pcm16(struct.pack("<2h", 1000, -1000)), 0.0)


class HttpUtilityTests(unittest.TestCase):
    def test_redact_url_removes_query_credentials(self) -> None:
        url = "https://example.invalid/v1?api_key=unit-test-key&model=tts-1"
        self.assertEqual(
            redact_url(url),
            "https://example.invalid/v1?api_key=<redacted>&model=tts-1",
        )
        self.assertEqual(
            redact_url("https://example.invalid/v1?token=abc&key=def"),
            "https://example.invalid/v1?token=<redacted>&key=<redacted>",
        )

    def test_append_query_handles_existing_query(self) -> None:
        self.assertEqual(
            append_query("https://example.invalid/v1/models?limit=10", "api_key", "a b"),
            "https://example.invalid/v1/models?limit=10&api_key=a+b",
        )

    def test_json_response_requires_an_object(self) -> None:
        self.assertEqual(json_response(HttpResponse(200, {}, b'{"ok": true}')), {"ok": True})
        with self.assertRaisesRegex(ProviderError, "invalid JSON"):
            json_response(HttpResponse(200, {}, b"not-json"))
        with self.assertRaisesRegex(ProviderError, "not an object"):
            json_response(HttpResponse(200, {}, b"[]"))

    def test_urllib_client_returns_bounded_response(self) -> None:
        class FakeResponse:
            status = 200
            headers = {"X-Test": "yes"}

            def __init__(self, body: bytes) -> None:
                self.body = body

            def read(self, amount: int = -1) -> bytes:
                return self.body[:amount] if amount >= 0 else self.body

            def __enter__(self) -> "FakeResponse":
                return self

            def __exit__(self, *_args: object) -> None:
                return None

        with patch("conviflow.http.urllib.request.urlopen", return_value=FakeResponse(b"hello")):
            client = UrllibHttpClient(max_response_bytes=16)
            response = client.request("GET", "https://example.invalid/v1/models")
            self.assertEqual(response.status, 200)
            self.assertEqual(response.body, b"hello")
            self.assertEqual(response.headers["x-test"], "yes")

        with patch("conviflow.http.urllib.request.urlopen", return_value=FakeResponse(b"toolong")):
            client = UrllibHttpClient(max_response_bytes=3)
            with self.assertRaisesRegex(ProviderError, "size limit"):
                client.request("GET", "https://example.invalid/v1/models")

    def test_urllib_client_can_refuse_redirects(self) -> None:
        import urllib.error

        opened: list[str] = []

        class FakeOpener:
            def open(self, request: object, timeout: float = 30.0) -> object:
                opened.append(getattr(request, "full_url"))
                raise urllib.error.HTTPError(
                    getattr(request, "full_url"), 302, "Found", {}, None
                )

        with patch(
            "conviflow.http.urllib.request.build_opener", return_value=FakeOpener()
        ):
            client = UrllibHttpClient(allow_redirects=False)
            with self.assertRaisesRegex(ProviderError, "HTTP 302"):
                client.request("GET", "https://example.invalid/start")
        self.assertEqual(opened, ["https://example.invalid/start"])


if __name__ == "__main__":
    unittest.main()
