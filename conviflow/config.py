# Developed By Ernest Manamela
"""Configuration loading and validation for Convi-Flow.

Secrets are never read from YAML. Configuration stores only the *names* of
environment variables that hold secrets, and those names are resolved at the
point of use. This keeps accidental config dumps safe.
"""

from __future__ import annotations

import os
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Mapping

from .errors import ConfigError


@dataclass(frozen=True)
class ServiceConfig:
    host: str = "127.0.0.1"
    port: int = 8090
    log_level: str = "INFO"
    max_sessions: int = 32
    admin_enabled: bool = False
    admin_basic_auth_user_env: str | None = None
    admin_basic_auth_password_env: str | None = None


@dataclass(frozen=True)
class FreeSWITCHConfig:
    esl_host: str = "127.0.0.1"
    esl_port: int = 8021
    esl_password_env: str = "FREESWITCH_ESL_PASSWORD"
    outbound_host: str = "127.0.0.1"
    outbound_port: int = 8040
    # FreeSWITCH domain used by extension-status (sofia_contact) tool lookups.
    domain: str = ""
    media_host: str = "127.0.0.1"
    media_port: int = 8091
    media_path: str = "/audio"
    sample_rate: int = 16000
    mix_type: str = "mixed"
    bidirectional_audio: bool = True
    binary_audio_stream: bool = True
    audio_fork_available: bool = False
    bug_name: str = "conviflow"
    media_basic_auth_user_env: str | None = None
    media_basic_auth_password_env: str | None = None
    tls_certfile: str | None = None
    tls_keyfile: str | None = None


@dataclass(frozen=True)
class ESLConfig:
    """Connection settings for one-shot inbound ESL command sockets."""

    host: str = "127.0.0.1"
    port: int = 8021
    password_env: str = "FREESWITCH_ESL_PASSWORD"
    connect_timeout_sec: float = 5.0
    command_timeout_sec: float = 5.0
    response_limit_bytes: int = 1024 * 1024
    audio_fork_available: bool = False
    bug_name: str = "conviflow"

    @classmethod
    def from_freeswitch(cls, config: "FreeSWITCHConfig") -> "ESLConfig":
        return cls(
            host=config.esl_host,
            port=config.esl_port,
            password_env=config.esl_password_env,
            audio_fork_available=config.audio_fork_available,
            bug_name=config.bug_name,
        )


@dataclass(frozen=True)
class VoiceStudioConfig:
    base_url: str = "http://127.0.0.1:3900/v1"
    api_key_env: str = "VOICESTUDIO_API_KEY"
    auth_mode: str = "query"
    stt_model: str = "whisper-1"
    tts_model: str = "tts-1"
    tts_voice: str = "alloy"
    tts_response_format: str = "pcm"
    tts_source_sample_rate: int = 24000
    language: str | None = "en"
    request_timeout_sec: float = 120.0
    request_attempts: int = 3
    retry_delay_sec: float = 1.0
    max_audio_bytes: int = 8 * 1024 * 1024


@dataclass(frozen=True)
class DeepgramConfig:
    """Cloud STT settings for the Deepgram listen API."""

    api_key_env: str = "DEEPGRAM_API_KEY"
    base_url: str = "https://api.deepgram.com/v1"
    model: str = "nova-2"
    language: str | None = "en"
    request_timeout_sec: float = 30.0
    max_audio_bytes: int = 8 * 1024 * 1024
    max_response_bytes: int = 4 * 1024 * 1024


@dataclass(frozen=True)
class ElevenLabsConfig:
    """Cloud TTS settings for the ElevenLabs text-to-speech API."""

    api_key_env: str = "ELEVENLABS_API_KEY"
    base_url: str = "https://api.elevenlabs.io/v1"
    voice_id: str = ""
    model: str = "eleven_multilingual_v2"
    output_format: str = "pcm_16000"
    request_timeout_sec: float = 60.0
    max_response_bytes: int = 8 * 1024 * 1024


@dataclass(frozen=True)
class SpeechConfig:
    """Selects the STT and TTS providers used for a call."""

    stt_provider: str = "voicestudio"
    tts_provider: str = "voicestudio"
    deepgram: DeepgramConfig = field(default_factory=DeepgramConfig)
    elevenlabs: ElevenLabsConfig = field(default_factory=ElevenLabsConfig)


@dataclass(frozen=True)
class LLMConfig:
    base_url: str = "https://api.openai.com/v1"
    api_key_env: str = "CONVIFLOW_LLM_API_KEY"
    model: str = "gpt-4o-mini"
    temperature: float = 0.4
    max_tokens: int = 150
    request_timeout_sec: float = 60.0


@dataclass(frozen=True)
class ConversationConfig:
    system_prompt: str = (
        "You are Convi-Flow, a concise phone assistant. Answer in one or two "
        "short sentences. Never invent facts or promise actions you cannot perform."
    )
    greeting: str = "Hello, this is Convi-Flow. How can I help you today?"
    goodbye: str = "Goodbye."
    hangup_markers: tuple[str, ...] = ("goodbye", "bye", "that is all", "that's all")
    chunk_ms: int = 320
    silence_ms: int = 700
    min_speech_ms: int = 250
    max_utterance_ms: int = 10000
    energy_threshold: int = 1800
    barge_in_enabled: bool = False
    barge_in_min_speech_ms: int = 500
    provider_failure_message: str = (
        "I'm having trouble connecting to my speech service. Please try again later."
    )
    # No-input watchdog: when the caller stays silent this long after the agent
    # finishes speaking, the reprompt is played; after no_input_max_prompts
    # consecutive silent windows the call is ended. Zero disables the watchdog.
    no_input_timeout_sec: float = 20.0
    no_input_max_prompts: int = 2
    no_input_reprompt: str = "Are you still there?"


@dataclass(frozen=True)
class OperatorConfig:
    """Optional operator persistence for live calls."""

    calls_db: str | None = None
    # Optional Agent database shared with the operator API. When set, the
    # default Agent's tools_policy enables in-call telephony tools.
    agents_db: str | None = None
    default_agent_slug: str = "default"


@dataclass(frozen=True)
class Settings:
    service: ServiceConfig = field(default_factory=ServiceConfig)
    freeswitch: FreeSWITCHConfig = field(default_factory=FreeSWITCHConfig)
    voicestudio: VoiceStudioConfig = field(default_factory=VoiceStudioConfig)
    speech: SpeechConfig = field(default_factory=SpeechConfig)
    llm: LLMConfig = field(default_factory=LLMConfig)
    conversation: ConversationConfig = field(default_factory=ConversationConfig)
    operator: OperatorConfig = field(default_factory=OperatorConfig)

    def redacted(self) -> dict[str, Any]:
        """Return a JSON-safe view containing env var names, never env values."""
        return asdict(self)


def require_env(name: str) -> str:
    """Read a required secret from the environment without echoing its value."""
    value = os.environ.get(name)
    if value is None or not value.strip():
        raise ConfigError(f"Required environment variable {name!r} is not set")
    return value.strip()


def optional_env(name: str | None) -> str | None:
    if not name:
        return None
    value = os.environ.get(name)
    if value is None or not value.strip():
        return None
    return value.strip()


def _section(data: Mapping[str, Any], name: str) -> Mapping[str, Any]:
    value = data.get(name, {})
    if value is None:
        return {}
    if not isinstance(value, Mapping):
        raise ConfigError(f"Config section {name!r} must be a mapping")
    return value


def _str(mapping: Mapping[str, Any], key: str, default: str) -> str:
    value = mapping.get(key, default)
    if value is None:
        return default
    if not isinstance(value, str):
        raise ConfigError(f"Config key {key!r} must be a string")
    return value.strip()


def _optional_str(mapping: Mapping[str, Any], key: str, default: str | None = None) -> str | None:
    value = mapping.get(key, default)
    if value is None:
        return None
    if not isinstance(value, str):
        raise ConfigError(f"Config key {key!r} must be a string")
    return value.strip() or None


def _int(mapping: Mapping[str, Any], key: str, default: int, *, minimum: int = 1) -> int:
    value = mapping.get(key, default)
    if isinstance(value, bool) or not isinstance(value, int):
        raise ConfigError(f"Config key {key!r} must be an integer")
    if value < minimum:
        raise ConfigError(f"Config key {key!r} must be >= {minimum}")
    return value


def _float(mapping: Mapping[str, Any], key: str, default: float, *, minimum: float = 0.0) -> float:
    value = mapping.get(key, default)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ConfigError(f"Config key {key!r} must be a number")
    result = float(value)
    if result <= minimum:
        raise ConfigError(f"Config key {key!r} must be > {minimum}")
    return result


def _nonnegative_float(mapping: Mapping[str, Any], key: str, default: float) -> float:
    value = mapping.get(key, default)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ConfigError(f"Config key {key!r} must be a number")
    result = float(value)
    if result < 0:
        raise ConfigError(f"Config key {key!r} must be >= 0")
    return result


def _bool(mapping: Mapping[str, Any], key: str, default: bool) -> bool:
    value = mapping.get(key, default)
    if not isinstance(value, bool):
        raise ConfigError(f"Config key {key!r} must be true or false")
    return value


def _env_name(mapping: Mapping[str, Any], key: str, default: str) -> str:
    name = _str(mapping, key, default)
    if not name.isidentifier():
        raise ConfigError(f"Config key {key!r} must be a valid environment variable name")
    return name


def _optional_env_name(mapping: Mapping[str, Any], key: str) -> str | None:
    if key not in mapping:
        return None
    name = _optional_str(mapping, key)
    if name is None:
        return None
    if not name.isidentifier():
        raise ConfigError(f"Config key {key!r} must be a valid environment variable name")
    return name


def _tuple_of_str(mapping: Mapping[str, Any], key: str, default: tuple[str, ...]) -> tuple[str, ...]:
    value = mapping.get(key, list(default))
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ConfigError(f"Config key {key!r} must be a list of strings")
    return tuple(item.strip().lower() for item in value if item.strip())


def _validate_http_url(value: str, key: str) -> str:
    value = value.rstrip("/")
    if not (value.startswith("http://") or value.startswith("https://")):
        raise ConfigError(f"Config key {key!r} must start with http:// or https://")
    return value


def _validate_ws_url(value: str, key: str) -> str:
    value = value.rstrip("/")
    if not (value.startswith("ws://") or value.startswith("wss://")):
        raise ConfigError(f"Config key {key!r} must start with ws:// or wss://")
    return value


def load_settings(path: str | Path) -> Settings:
    """Load and validate a Convi-Flow YAML configuration file."""
    config_path = Path(path)
    try:
        raw = config_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ConfigError(f"Cannot read config file {config_path}: {exc}") from exc

    try:
        import yaml  # PyYAML
    except ImportError as exc:  # pragma: no cover - exercised only on bare installs
        raise ConfigError("PyYAML is required to load Convi-Flow configuration") from exc

    try:
        data = yaml.safe_load(raw) or {}
    except Exception as exc:
        raise ConfigError(f"Invalid YAML in {config_path}: {exc}") from exc
    if not isinstance(data, Mapping):
        raise ConfigError("Config root must be a mapping")

    service_raw = _section(data, "service")
    fs_raw = _section(data, "freeswitch")
    vs_raw = _section(data, "voicestudio")
    speech_raw = _section(data, "speech")
    llm_raw = _section(data, "llm")
    conv_raw = _section(data, "conversation")
    operator_raw = _section(data, "operator")

    admin_user_env = _optional_env_name(service_raw, "admin_basic_auth_user_env")
    admin_password_env = _optional_env_name(service_raw, "admin_basic_auth_password_env")
    if bool(admin_user_env) != bool(admin_password_env):
        raise ConfigError(
            "service.admin_basic_auth_user_env and admin_basic_auth_password_env "
            "must be set together"
        )
    admin_enabled = _bool(service_raw, "admin_enabled", False)
    if admin_enabled and not (admin_user_env and admin_password_env):
        raise ConfigError(
            "service.admin_enabled requires admin_basic_auth_user_env and "
            "admin_basic_auth_password_env so the admin API is never unauthenticated"
        )
    service = ServiceConfig(
        host=_str(service_raw, "host", "127.0.0.1"),
        port=_int(service_raw, "port", 8090),
        log_level=_str(service_raw, "log_level", "INFO").upper(),
        max_sessions=_int(service_raw, "max_sessions", 32),
        admin_enabled=admin_enabled,
        admin_basic_auth_user_env=admin_user_env,
        admin_basic_auth_password_env=admin_password_env,
    )

    sample_rate = _int(fs_raw, "sample_rate", 16000)
    if sample_rate < 8000 or sample_rate % 8000 != 0:
        raise ConfigError("freeswitch.sample_rate must be a multiple of 8000 and >= 8000")
    mix_type = _str(fs_raw, "mix_type", "mixed").lower()
    if mix_type not in {"mono", "mixed"}:
        raise ConfigError("freeswitch.mix_type must be mono or mixed; stereo requires deinterleaving")
    media_path = _str(fs_raw, "media_path", "/audio")
    if not media_path.startswith("/"):
        raise ConfigError("freeswitch.media_path must start with /")
    freeswitch = FreeSWITCHConfig(
        esl_host=_str(fs_raw, "esl_host", "127.0.0.1"),
        esl_port=_int(fs_raw, "esl_port", 8021),
        esl_password_env=_env_name(fs_raw, "esl_password_env", "FREESWITCH_ESL_PASSWORD"),
        outbound_host=_str(fs_raw, "outbound_host", "127.0.0.1"),
        outbound_port=_int(fs_raw, "outbound_port", 8040),
        domain=_str(fs_raw, "domain", ""),
        media_host=_str(fs_raw, "media_host", "127.0.0.1"),
        media_port=_int(fs_raw, "media_port", 8091),
        media_path=media_path,
        sample_rate=sample_rate,
        mix_type=mix_type,
        bidirectional_audio=_bool(fs_raw, "bidirectional_audio", True),
        binary_audio_stream=_bool(fs_raw, "binary_audio_stream", True),
        audio_fork_available=_bool(fs_raw, "audio_fork_available", False),
        bug_name=_str(fs_raw, "bug_name", "conviflow"),
        media_basic_auth_user_env=_optional_env_name(fs_raw, "media_basic_auth_user_env"),
        media_basic_auth_password_env=_optional_env_name(fs_raw, "media_basic_auth_password_env"),
        tls_certfile=_optional_str(fs_raw, "tls_certfile"),
        tls_keyfile=_optional_str(fs_raw, "tls_keyfile"),
    )
    if bool(freeswitch.tls_certfile) != bool(freeswitch.tls_keyfile):
        raise ConfigError("freeswitch.tls_certfile and tls_keyfile must be set together")
    if bool(freeswitch.media_basic_auth_user_env) != bool(freeswitch.media_basic_auth_password_env):
        raise ConfigError(
            "freeswitch.media_basic_auth_user_env and media_basic_auth_password_env "
            "must be set together"
        )

    response_format = _str(vs_raw, "tts_response_format", "pcm").lower()
    if response_format not in {"pcm", "wav"}:
        raise ConfigError("voicestudio.tts_response_format must be pcm or wav")
    auth_mode = _str(vs_raw, "auth_mode", "query").lower()
    if auth_mode not in {"query", "bearer"}:
        raise ConfigError("voicestudio.auth_mode must be query or bearer")
    tts_source_rate = _int(vs_raw, "tts_source_sample_rate", 24000)
    if tts_source_rate < 8000 or tts_source_rate % 8000 != 0:
        raise ConfigError("voicestudio.tts_source_sample_rate must be a multiple of 8000")
    voicestudio = VoiceStudioConfig(
        base_url=_validate_http_url(_str(vs_raw, "base_url", "http://127.0.0.1:3900/v1"), "voicestudio.base_url"),
        api_key_env=_env_name(vs_raw, "api_key_env", "VOICESTUDIO_API_KEY"),
        auth_mode=auth_mode,
        stt_model=_str(vs_raw, "stt_model", "whisper-1"),
        tts_model=_str(vs_raw, "tts_model", "tts-1"),
        tts_voice=_str(vs_raw, "tts_voice", "alloy"),
        tts_response_format=response_format,
        tts_source_sample_rate=tts_source_rate,
        language=_optional_str(vs_raw, "language", "en"),
        request_timeout_sec=_float(vs_raw, "request_timeout_sec", 120.0),
        request_attempts=_int(vs_raw, "request_attempts", 3),
        retry_delay_sec=_nonnegative_float(vs_raw, "retry_delay_sec", 1.0),
        max_audio_bytes=_int(vs_raw, "max_audio_bytes", 8 * 1024 * 1024),
    )

    stt_provider = _str(speech_raw, "stt_provider", "voicestudio").lower()
    if stt_provider not in {"voicestudio", "deepgram"}:
        raise ConfigError("speech.stt_provider must be voicestudio or deepgram")
    tts_provider = _str(speech_raw, "tts_provider", "voicestudio").lower()
    if tts_provider not in {"voicestudio", "elevenlabs"}:
        raise ConfigError("speech.tts_provider must be voicestudio or elevenlabs")
    deepgram_raw = _section(speech_raw, "deepgram")
    deepgram = DeepgramConfig(
        api_key_env=_env_name(deepgram_raw, "api_key_env", "DEEPGRAM_API_KEY"),
        base_url=_validate_http_url(
            _str(deepgram_raw, "base_url", "https://api.deepgram.com/v1"),
            "speech.deepgram.base_url",
        ),
        model=_str(deepgram_raw, "model", "nova-2"),
        language=_optional_str(deepgram_raw, "language", "en"),
        request_timeout_sec=_float(deepgram_raw, "request_timeout_sec", 30.0),
        max_audio_bytes=_int(deepgram_raw, "max_audio_bytes", 8 * 1024 * 1024),
        max_response_bytes=_int(deepgram_raw, "max_response_bytes", 4 * 1024 * 1024),
    )
    elevenlabs_raw = _section(speech_raw, "elevenlabs")
    elevenlabs = ElevenLabsConfig(
        api_key_env=_env_name(elevenlabs_raw, "api_key_env", "ELEVENLABS_API_KEY"),
        base_url=_validate_http_url(
            _str(elevenlabs_raw, "base_url", "https://api.elevenlabs.io/v1"),
            "speech.elevenlabs.base_url",
        ),
        voice_id=_str(elevenlabs_raw, "voice_id", ""),
        model=_str(elevenlabs_raw, "model", "eleven_multilingual_v2"),
        output_format=_str(elevenlabs_raw, "output_format", "pcm_16000"),
        request_timeout_sec=_float(elevenlabs_raw, "request_timeout_sec", 60.0),
        max_response_bytes=_int(elevenlabs_raw, "max_response_bytes", 8 * 1024 * 1024),
    )
    if not re.fullmatch(r"pcm_[0-9]{4,5}", elevenlabs.output_format):
        raise ConfigError("speech.elevenlabs.output_format must be pcm_<sample_rate>")
    if tts_provider == "elevenlabs" and not elevenlabs.voice_id:
        raise ConfigError("speech.elevenlabs.voice_id is required when tts_provider is elevenlabs")
    if deepgram.request_timeout_sec <= 0 or elevenlabs.request_timeout_sec <= 0:
        raise ConfigError("speech provider timeouts must be positive")
    speech = SpeechConfig(
        stt_provider=stt_provider,
        tts_provider=tts_provider,
        deepgram=deepgram,
        elevenlabs=elevenlabs,
    )

    llm = LLMConfig(
        base_url=_validate_http_url(_str(llm_raw, "base_url", "https://api.openai.com/v1"), "llm.base_url"),
        api_key_env=_env_name(llm_raw, "api_key_env", "CONVIFLOW_LLM_API_KEY"),
        model=_str(llm_raw, "model", "gpt-4o-mini"),
        temperature=_float(llm_raw, "temperature", 0.4, minimum=-1.0),
        max_tokens=_int(llm_raw, "max_tokens", 150),
        request_timeout_sec=_float(llm_raw, "request_timeout_sec", 60.0),
    )

    system_prompt = _str(conv_raw, "system_prompt", ConversationConfig.system_prompt)
    greeting = _str(conv_raw, "greeting", ConversationConfig.greeting)
    if not system_prompt or not greeting:
        raise ConfigError("conversation.system_prompt and greeting must not be empty")
    conversation = ConversationConfig(
        system_prompt=system_prompt,
        greeting=greeting,
        goodbye=_str(conv_raw, "goodbye", ConversationConfig.goodbye),
        hangup_markers=_tuple_of_str(conv_raw, "hangup_markers", ConversationConfig.hangup_markers),
        chunk_ms=_int(conv_raw, "chunk_ms", 320),
        silence_ms=_int(conv_raw, "silence_ms", 700),
        min_speech_ms=_int(conv_raw, "min_speech_ms", 250),
        max_utterance_ms=_int(conv_raw, "max_utterance_ms", 10000),
        energy_threshold=_int(conv_raw, "energy_threshold", 1800),
        barge_in_enabled=_bool(conv_raw, "barge_in_enabled", False),
        barge_in_min_speech_ms=_int(conv_raw, "barge_in_min_speech_ms", 500),
        provider_failure_message=_str(
            conv_raw,
            "provider_failure_message",
            ConversationConfig.provider_failure_message,
        ),
        no_input_timeout_sec=_float(conv_raw, "no_input_timeout_sec", 20.0),
        no_input_max_prompts=_int(conv_raw, "no_input_max_prompts", 2, minimum=0),
        no_input_reprompt=_str(
            conv_raw,
            "no_input_reprompt",
            ConversationConfig.no_input_reprompt,
        ),
    )
    if conversation.min_speech_ms > conversation.max_utterance_ms:
        raise ConfigError("conversation.min_speech_ms cannot exceed max_utterance_ms")
    if conversation.barge_in_min_speech_ms > conversation.max_utterance_ms:
        raise ConfigError("conversation.barge_in_min_speech_ms cannot exceed max_utterance_ms")
    if conversation.no_input_timeout_sec > 300.0:
        raise ConfigError("conversation.no_input_timeout_sec must be <= 300.0")
    if conversation.no_input_max_prompts > 10:
        raise ConfigError("conversation.no_input_max_prompts must be <= 10")
    if conversation.no_input_max_prompts > 0 and not conversation.no_input_reprompt:
        raise ConfigError(
            "conversation.no_input_reprompt must not be empty when "
            "no_input_max_prompts is positive"
        )

    return Settings(
        service=service,
        freeswitch=freeswitch,
        voicestudio=voicestudio,
        speech=speech,
        llm=llm,
        conversation=conversation,
        operator=OperatorConfig(
            calls_db=_optional_str(operator_raw, "calls_db"),
            agents_db=_optional_str(operator_raw, "agents_db"),
            default_agent_slug=_str(operator_raw, "default_agent_slug", "default"),
        ),
    )
