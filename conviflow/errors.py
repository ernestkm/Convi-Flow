# Developed By Ernest Manamela
"""Shared exception types for Convi-Flow."""


class ConviFlowError(Exception):
    """Base class for Convi-Flow errors."""


class ConfigError(ConviFlowError):
    """Configuration is missing, invalid, or unsafe."""


class ProviderError(ConviFlowError):
    """An upstream speech or language provider call failed."""


class TelephonyError(ConviFlowError):
    """FreeSWITCH ESL or media control failed."""


class CallControlError(TelephonyError):
    """A FreeSWITCH ESL call-control operation failed."""


class ToolError(ConviFlowError):
    """A telephony tool request was disabled, invalid, or failed."""


class MediaProtocolError(ConviFlowError):
    """A media WebSocket peer violated the expected protocol."""
