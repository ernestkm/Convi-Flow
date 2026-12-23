# Developed By Ernest Manamela
"""Bounded telephony tool registry for Convi-Flow.

Tools are declared with explicit argument schemas and run only when an Agent's
``tools_policy`` enables them. Policies are validated before storage so a
malformed policy fails closed instead of silently enabling call control.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Mapping, Protocol

from .errors import ConfigError, ToolError
from .freeswitch.esl import CONTEXT_PATTERN, DESTINATION_PATTERN, ExtensionStatus

TRANSFER_TOOL = "transfer"
EXTENSION_STATUS_TOOL = "extension_status"
VOICEMAIL_TOOL = "voicemail"
MAX_TRANSFER_DESTINATIONS = 64
MAX_VOICEMAIL_MAILBOXES = 64
TRANSFER_MODES = ("selected", "any")
TRANSFER_LEGS = ("aleg", "bleg", "both")
DEFAULT_VOICEMAIL_PROFILE = "default"


@dataclass(frozen=True)
class ToolDefinition:
    """One tool's name, description, and JSON-schema-style parameters."""

    name: str
    description: str
    parameters: dict[str, Any]


TOOL_DEFINITIONS: dict[str, ToolDefinition] = {
    TRANSFER_TOOL: ToolDefinition(
        name=TRANSFER_TOOL,
        description="Transfer the active call to an allowed extension.",
        parameters={
            "type": "object",
            "properties": {
                "destination": {
                    "type": "string",
                    "description": "Extension to transfer the call to.",
                },
                "leg": {"type": "string", "enum": list(TRANSFER_LEGS)},
                "dialplan": {"type": "string"},
                "context": {"type": "string"},
            },
            "required": ["destination"],
            "additionalProperties": False,
        },
    ),
    EXTENSION_STATUS_TOOL: ToolDefinition(
        name=EXTENSION_STATUS_TOOL,
        description="Check whether an extension is currently registered.",
        parameters={
            "type": "object",
            "properties": {
                "extension": {"type": "string"},
                "profile": {"type": "string"},
            },
            "required": ["extension"],
            "additionalProperties": False,
        },
    ),
    VOICEMAIL_TOOL: ToolDefinition(
        name=VOICEMAIL_TOOL,
        description="Send the call to a mailbox so the caller can leave a message.",
        parameters={
            "type": "object",
            "properties": {
                "mailbox": {
                    "type": "string",
                    "description": "Mailbox extension to leave the message in.",
                }
            },
            "required": ["mailbox"],
            "additionalProperties": False,
        },
    ),
}


class TelephonyTools(Protocol):
    """The ESL operations the tool registry is allowed to call."""

    def transfer(
        self,
        call_uuid: str,
        destination: str,
        *,
        leg: str = "aleg",
        dialplan: str | None = None,
        context: str | None = None,
    ) -> None: ...

    def extension_status(
        self, extension: str, domain: str, *, profile: str | None = None
    ) -> ExtensionStatus: ...

    def voicemail(
        self,
        call_uuid: str,
        mailbox: str,
        domain: str,
        *,
        profile: str = DEFAULT_VOICEMAIL_PROFILE,
    ) -> None: ...


@dataclass(frozen=True)
class ToolContext:
    """Per-call state a tool needs to act."""

    esl: TelephonyTools
    call_uuid: str
    domain: str


def _validate_token(value: Any, pattern: re.Pattern[str], name: str) -> str:
    if not isinstance(value, str) or pattern.fullmatch(value) is None:
        raise ConfigError(f"{name} must be a single token")
    return value


def _validate_transfer_options(options: dict[str, Any]) -> dict[str, Any]:
    unknown = sorted(set(options) - {"mode", "destinations"})
    if unknown:
        raise ConfigError(f"Unknown transfer option: {unknown[0]}")
    mode = options.get("mode", "selected")
    if mode not in TRANSFER_MODES:
        raise ConfigError("transfer mode must be 'selected' or 'any'")
    raw_destinations = options.get("destinations", [])
    if not isinstance(raw_destinations, list):
        raise ConfigError("transfer destinations must be a list")
    if len(raw_destinations) > MAX_TRANSFER_DESTINATIONS:
        raise ConfigError(
            f"transfer destinations must contain at most {MAX_TRANSFER_DESTINATIONS} entries"
        )
    destinations: list[str] = []
    for raw in raw_destinations:
        destination = _validate_token(raw, DESTINATION_PATTERN, "destination")
        if destination in destinations:
            raise ConfigError(f"transfer destinations contain a duplicate: {destination}")
        destinations.append(destination)
    return {"mode": mode, "destinations": destinations}


def _validate_voicemail_options(options: dict[str, Any]) -> dict[str, Any]:
    unknown = sorted(set(options) - {"mode", "mailboxes", "profile"})
    if unknown:
        raise ConfigError(f"Unknown voicemail option: {unknown[0]}")
    mode = options.get("mode", "selected")
    if mode not in TRANSFER_MODES:
        raise ConfigError("voicemail mode must be 'selected' or 'any'")
    raw_mailboxes = options.get("mailboxes", [])
    if not isinstance(raw_mailboxes, list):
        raise ConfigError("voicemail mailboxes must be a list")
    if len(raw_mailboxes) > MAX_VOICEMAIL_MAILBOXES:
        raise ConfigError(
            f"voicemail mailboxes must contain at most {MAX_VOICEMAIL_MAILBOXES} entries"
        )
    mailboxes: list[str] = []
    for raw in raw_mailboxes:
        mailbox = _validate_token(raw, DESTINATION_PATTERN, "mailbox")
        if mailbox in mailboxes:
            raise ConfigError(f"voicemail mailboxes contain a duplicate: {mailbox}")
        mailboxes.append(mailbox)
    profile = _validate_token(
        options.get("profile", DEFAULT_VOICEMAIL_PROFILE),
        CONTEXT_PATTERN,
        "voicemail profile",
    )
    return {"mode": mode, "mailboxes": mailboxes, "profile": profile}


def _validate_tool_options(name: str, options: dict[str, Any]) -> dict[str, Any]:
    if name == TRANSFER_TOOL:
        return _validate_transfer_options(options)
    if name == EXTENSION_STATUS_TOOL:
        if options:
            raise ConfigError(f"Unknown extension_status option: {sorted(options)[0]}")
        return {}
    if name == VOICEMAIL_TOOL:
        return _validate_voicemail_options(options)
    raise ConfigError(f"Unknown tool {name!r} in tools policy")


def validate_tools_policy(policy: Any) -> dict[str, dict[str, Any]]:
    """Return a normalized policy or raise ConfigError when it is unsafe."""
    if policy is None:
        return {}
    if not isinstance(policy, dict):
        raise ConfigError("Tools policy must be an object")
    normalized: dict[str, dict[str, Any]] = {}
    for name, options in policy.items():
        if not isinstance(name, str) or name not in TOOL_DEFINITIONS:
            raise ConfigError(f"Unknown tool {name!r} in tools policy")
        if options is None:
            options = {}
        if not isinstance(options, dict):
            raise ConfigError(f"Tool {name!r} options must be an object")
        normalized[name] = _validate_tool_options(name, options)
    return normalized


def _tool_token(value: Any, pattern: re.Pattern[str], name: str) -> str:
    if not isinstance(value, str) or pattern.fullmatch(value) is None:
        raise ToolError(f"{name} must be a single token")
    return value


class ToolRegistry:
    """Execute only the tools a validated policy enables."""

    def __init__(self, policy: Mapping[str, Any] | None = None) -> None:
        self.policy = validate_tools_policy(policy)

    def enabled(self) -> tuple[str, ...]:
        return tuple(name for name in TOOL_DEFINITIONS if name in self.policy)

    def definitions(self) -> list[ToolDefinition]:
        return [TOOL_DEFINITIONS[name] for name in self.enabled()]

    def execute(
        self,
        name: str,
        arguments: Mapping[str, Any],
        context: ToolContext,
    ) -> dict[str, Any]:
        if name not in self.policy:
            raise ToolError(f"Tool {name!r} is not enabled")
        if not isinstance(arguments, Mapping):
            raise ToolError(f"Tool {name!r} arguments must be an object")
        if name == TRANSFER_TOOL:
            return self._execute_transfer(arguments, context)
        if name == EXTENSION_STATUS_TOOL:
            return self._execute_extension_status(arguments, context)
        if name == VOICEMAIL_TOOL:
            return self._execute_voicemail(arguments, context)
        raise ToolError(f"Unknown tool {name!r}")

    def _execute_transfer(
        self, arguments: Mapping[str, Any], context: ToolContext
    ) -> dict[str, Any]:
        unknown = sorted(set(arguments) - {"destination", "leg", "dialplan", "context"})
        if unknown:
            raise ToolError(f"Unknown transfer argument: {unknown[0]}")
        destination = _tool_token(
            arguments.get("destination"), DESTINATION_PATTERN, "destination"
        )
        leg = arguments.get("leg", "aleg")
        if leg not in TRANSFER_LEGS:
            raise ToolError("Transfer leg must be aleg, bleg or both")
        dialplan = arguments.get("dialplan")
        if dialplan is not None:
            dialplan = _tool_token(dialplan, CONTEXT_PATTERN, "dialplan")
        context_name = arguments.get("context")
        if context_name is not None:
            context_name = _tool_token(context_name, CONTEXT_PATTERN, "context")
        if context_name is not None and dialplan is None:
            raise ToolError("Transfer context requires a dialplan")
        policy = self.policy[TRANSFER_TOOL]
        if policy["mode"] == "selected" and destination not in policy["destinations"]:
            raise ToolError(
                f"Transfer destination {destination!r} is not allowed by this Agent's policy"
            )
        context.esl.transfer(
            context.call_uuid,
            destination,
            leg=leg,
            dialplan=dialplan,
            context=context_name,
        )
        return {
            "tool": TRANSFER_TOOL,
            "status": "ok",
            "handoff": True,
            "destination": destination,
            "leg": leg,
        }

    def _execute_extension_status(
        self, arguments: Mapping[str, Any], context: ToolContext
    ) -> dict[str, Any]:
        unknown = sorted(set(arguments) - {"extension", "profile"})
        if unknown:
            raise ToolError(f"Unknown extension_status argument: {unknown[0]}")
        extension = _tool_token(
            arguments.get("extension"), DESTINATION_PATTERN, "extension"
        )
        profile = arguments.get("profile")
        if profile is not None:
            profile = _tool_token(profile, CONTEXT_PATTERN, "profile")
        status = context.esl.extension_status(
            extension, context.domain, profile=profile
        )
        return {
            "tool": EXTENSION_STATUS_TOOL,
            "status": "ok",
            "extension": extension,
            "registered": status.registered,
            "contact": status.contact,
        }

    def _execute_voicemail(
        self, arguments: Mapping[str, Any], context: ToolContext
    ) -> dict[str, Any]:
        unknown = sorted(set(arguments) - {"mailbox"})
        if unknown:
            raise ToolError(f"Unknown voicemail argument: {unknown[0]}")
        mailbox = _tool_token(arguments.get("mailbox"), DESTINATION_PATTERN, "mailbox")
        policy = self.policy[VOICEMAIL_TOOL]
        if policy["mode"] == "selected" and mailbox not in policy["mailboxes"]:
            raise ToolError(
                f"Voicemail mailbox {mailbox!r} is not allowed by this Agent's policy"
            )
        if not context.domain:
            raise ToolError("voicemail requires a configured FreeSWITCH domain")
        context.esl.voicemail(
            context.call_uuid,
            mailbox,
            context.domain,
            profile=policy["profile"],
        )
        return {
            "tool": VOICEMAIL_TOOL,
            "status": "ok",
            "handoff": True,
            "mailbox": mailbox,
        }


__all__ = [
    "EXTENSION_STATUS_TOOL",
    "TOOL_DEFINITIONS",
    "TRANSFER_TOOL",
    "VOICEMAIL_TOOL",
    "TelephonyTools",
    "ToolContext",
    "ToolDefinition",
    "ToolRegistry",
    "validate_tools_policy",
]
