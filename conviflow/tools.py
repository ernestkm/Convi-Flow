# Developed By Ernest Manamela
"""Bounded telephony tool registry for Convi-Flow.

Tools are declared with explicit argument schemas and run only when an Agent's
``tools_policy`` enables them. Policies are validated before storage so a
malformed policy fails closed instead of silently enabling call control.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from string import Formatter
from typing import Any, Mapping, Protocol
from urllib.parse import quote, urlparse

from .errors import ConfigError, ProviderError, ToolError
from .freeswitch.esl import (
    CONTEXT_PATTERN,
    DESTINATION_PATTERN,
    DTMF_PATTERN,
    ExtensionStatus,
)
from .http import HttpClient, UrllibHttpClient

TRANSFER_TOOL = "transfer"
EXTENSION_STATUS_TOOL = "extension_status"
VOICEMAIL_TOOL = "voicemail"
SEND_DTMF_TOOL = "send_dtmf"
HANGUP_TOOL = "hangup"
HTTP_LOOKUP_TOOL = "http_lookup"
MAX_TRANSFER_DESTINATIONS = 64
MAX_HTTP_ENDPOINTS = 16
MAX_HTTP_PARAMS = 16
MAX_HTTP_PARAM_LENGTH = 256
MAX_HTTP_LOOKUP_BYTES = 64 * 1024
MAX_HTTP_LOOKUP_BODY_CHARS = 4000
DEFAULT_HTTP_TIMEOUT_SEC = 5.0
TRANSFER_MODES = ("selected", "any")
TRANSFER_LEGS = ("aleg", "bleg", "both")
ENDPOINT_NAME_PATTERN = re.compile(r"[a-z][a-z0-9_]{0,31}")


@dataclass(frozen=True)
class ToolDefinition:
    """One tool's name, description, and JSON-schema-style parameters."""

    name: str
    description: str
    parameters: dict[str, Any]


TOOL_DEFINITIONS: dict[str, ToolDefinition] = {
    TRANSFER_TOOL: ToolDefinition(
        name=TRANSFER_TOOL,
        description="Transfer the caller to a live extension (rings the phone).",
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
        description=(
            "Send the call directly to the configured voicemail mailbox. Use this "
            "when the caller wants to leave a message instead of ringing a phone."
        ),
        parameters={
            "type": "object",
            "properties": {
                "extension": {
                    "type": "string",
                    "description": "Optional; must match the configured voicemail extension or mailbox.",
                }
            },
            "additionalProperties": False,
        },
    ),
    SEND_DTMF_TOOL: ToolDefinition(
        name=SEND_DTMF_TOOL,
        description="Send DTMF digits to the call (for IVRs or extension entry).",
        parameters={
            "type": "object",
            "properties": {
                "digits": {
                    "type": "string",
                    "description": "1-64 characters of 0-9, A-D, *, #, w, or W.",
                }
            },
            "required": ["digits"],
            "additionalProperties": False,
        },
    ),
    HANGUP_TOOL: ToolDefinition(
        name=HANGUP_TOOL,
        description="End the call after a short goodbye.",
        parameters={
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
    ),
    HTTP_LOOKUP_TOOL: ToolDefinition(
        name=HTTP_LOOKUP_TOOL,
        description="Look up data from an operator-approved HTTP endpoint.",
        parameters={
            "type": "object",
            "properties": {
                "endpoint": {
                    "type": "string",
                    "description": "Named endpoint from the Agent's tools policy.",
                },
                "params": {
                    "type": "object",
                    "description": "Values for the endpoint URL placeholders.",
                    "additionalProperties": {"type": "string"},
                },
            },
            "required": ["endpoint"],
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

    def send_dtmf(self, call_uuid: str, digits: str) -> None: ...


@dataclass(frozen=True)
class ToolContext:
    """Per-call state a tool needs to act."""

    esl: TelephonyTools
    call_uuid: str
    domain: str
    http: HttpClient | None = None


def _validate_token(value: Any, pattern: re.Pattern[str], name: str) -> str:
    if not isinstance(value, str) or pattern.fullmatch(value) is None:
        raise ConfigError(f"{name} must be a single token")
    return value


def _validate_transfer_options(options: dict[str, Any]) -> dict[str, Any]:
    unknown = sorted(set(options) - {"mode", "destinations", "require_registered"})
    if unknown:
        raise ConfigError(f"Unknown transfer option: {unknown[0]}")
    require_registered = options.get("require_registered", False)
    if not isinstance(require_registered, bool):
        raise ConfigError("transfer require_registered must be a boolean")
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
    normalized = {"mode": mode, "destinations": destinations}
    if require_registered:
        normalized["require_registered"] = True
    return normalized


def _validate_voicemail_options(options: dict[str, Any]) -> dict[str, Any]:
    unknown = sorted(set(options) - {"extension", "mailbox", "dialplan", "context"})
    if unknown:
        raise ConfigError(f"Unknown voicemail option: {unknown[0]}")
    if "extension" not in options:
        raise ConfigError("voicemail extension is required")
    extension = _validate_token(
        options["extension"], DESTINATION_PATTERN, "voicemail extension"
    )
    mailbox = options.get("mailbox")
    if mailbox is not None:
        mailbox = _validate_token(mailbox, DESTINATION_PATTERN, "voicemail mailbox")
    dialplan = options.get("dialplan")
    if dialplan is not None:
        dialplan = _validate_token(dialplan, CONTEXT_PATTERN, "voicemail dialplan")
    context = options.get("context")
    if context is not None:
        context = _validate_token(context, CONTEXT_PATTERN, "voicemail context")
    if context is not None and dialplan is None:
        raise ConfigError("voicemail context requires a dialplan")
    normalized: dict[str, Any] = {"extension": extension}
    if mailbox is not None:
        normalized["mailbox"] = mailbox
    if dialplan is not None:
        normalized["dialplan"] = dialplan
    if context is not None:
        normalized["context"] = context
    return normalized


def _template_fields(template: str) -> list[str]:
    fields: list[str] = []
    for _literal, field_name, format_spec, conversion in Formatter().parse(template):
        if field_name is None:
            continue
        if format_spec or conversion:
            raise ConfigError("http_lookup endpoint placeholders cannot have formats")
        if ENDPOINT_NAME_PATTERN.fullmatch(field_name) is None:
            raise ConfigError("http_lookup placeholder names must be lowercase tokens")
        fields.append(field_name)
    if len(fields) > MAX_HTTP_PARAMS:
        raise ConfigError(
            f"http_lookup endpoint URLs may contain at most {MAX_HTTP_PARAMS} placeholders"
        )
    if len(set(fields)) != len(fields):
        raise ConfigError("http_lookup endpoint URLs cannot repeat a placeholder")
    return fields


def _validate_http_endpoint(template: Any) -> str:
    if not isinstance(template, str) or not template:
        raise ConfigError("http_lookup endpoint URLs must be non-empty strings")
    parsed = urlparse(template)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ConfigError("http_lookup endpoint URLs must be absolute http(s) URLs")
    if parsed.username or parsed.password:
        raise ConfigError("http_lookup endpoint URLs must not embed credentials")
    if parsed.fragment:
        raise ConfigError("http_lookup endpoint URLs must not contain fragments")
    try:
        _template_fields(template)
    except ValueError as exc:
        raise ConfigError("http_lookup endpoint URL has invalid braces") from exc
    return template


def _validate_http_lookup_options(options: dict[str, Any]) -> dict[str, Any]:
    unknown = sorted(set(options) - {"endpoints", "timeout_sec"})
    if unknown:
        raise ConfigError(f"Unknown http_lookup option: {unknown[0]}")
    endpoints = options.get("endpoints")
    if not isinstance(endpoints, dict) or not endpoints:
        raise ConfigError("http_lookup endpoints must be a non-empty object")
    if len(endpoints) > MAX_HTTP_ENDPOINTS:
        raise ConfigError(
            f"http_lookup endpoints must contain at most {MAX_HTTP_ENDPOINTS} entries"
        )
    normalized: dict[str, str] = {}
    for name, template in endpoints.items():
        if not isinstance(name, str) or ENDPOINT_NAME_PATTERN.fullmatch(name) is None:
            raise ConfigError("http_lookup endpoint names must be lowercase tokens")
        normalized[name] = _validate_http_endpoint(template)
    timeout = options.get("timeout_sec", DEFAULT_HTTP_TIMEOUT_SEC)
    if (
        isinstance(timeout, bool)
        or not isinstance(timeout, (int, float))
        or not 0.5 <= float(timeout) <= 30.0
    ):
        raise ConfigError("http_lookup timeout_sec must be between 0.5 and 30")
    return {"endpoints": normalized, "timeout_sec": float(timeout)}


def _validate_tool_options(name: str, options: dict[str, Any]) -> dict[str, Any]:
    if name == TRANSFER_TOOL:
        return _validate_transfer_options(options)
    if name == EXTENSION_STATUS_TOOL:
        if options:
            raise ConfigError(f"Unknown extension_status option: {sorted(options)[0]}")
        return {}
    if name == VOICEMAIL_TOOL:
        return _validate_voicemail_options(options)
    if name == SEND_DTMF_TOOL:
        if options:
            raise ConfigError(f"Unknown send_dtmf option: {sorted(options)[0]}")
        return {}
    if name == HANGUP_TOOL:
        if options:
            raise ConfigError(f"Unknown hangup option: {sorted(options)[0]}")
        return {}
    if name == HTTP_LOOKUP_TOOL:
        return _validate_http_lookup_options(options)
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
        if name == HTTP_LOOKUP_TOOL:
            return self._execute_http_lookup(arguments, context)
        if name == SEND_DTMF_TOOL:
            return self._execute_send_dtmf(arguments, context)
        if name == HANGUP_TOOL:
            return self._execute_hangup(arguments)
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
        if policy.get("require_registered"):
            if not context.domain:
                raise ToolError("transfer requires a configured FreeSWITCH domain")
            status = context.esl.extension_status(destination, context.domain)
            if not status.registered:
                raise ToolError(
                    f"Transfer destination {destination!r} is not registered"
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
        raw_extension = arguments.get("extension")
        if isinstance(raw_extension, str):
            # Spoken numbers often arrive as "1 001"; spaces are not meaningful
            # in an extension, but CR/LF stay rejected by the token pattern.
            raw_extension = re.sub(r"[ \t]+", "", raw_extension)
        extension = _tool_token(raw_extension, DESTINATION_PATTERN, "extension")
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
        unknown = sorted(set(arguments) - {"extension"})
        if unknown:
            raise ToolError(f"Unknown voicemail argument: {unknown[0]}")
        policy = self.policy[VOICEMAIL_TOOL]
        requested = arguments.get("extension")
        allowed = {policy["extension"]}
        if policy.get("mailbox"):
            allowed.add(policy["mailbox"])
        if requested is not None and requested not in allowed:
            raise ToolError(
                f"Voicemail extension {requested!r} is not allowed by this Agent's policy"
            )
        context.esl.transfer(
            context.call_uuid,
            policy["extension"],
            dialplan=policy.get("dialplan"),
            context=policy.get("context"),
        )
        return {
            "tool": VOICEMAIL_TOOL,
            "status": "ok",
            "handoff": True,
            "destination": policy["extension"],
        }

    def _execute_send_dtmf(
        self, arguments: Mapping[str, Any], context: ToolContext
    ) -> dict[str, Any]:
        unknown = sorted(set(arguments) - {"digits"})
        if unknown:
            raise ToolError(f"Unknown send_dtmf argument: {unknown[0]}")
        digits = arguments.get("digits")
        if not isinstance(digits, str) or DTMF_PATTERN.fullmatch(digits) is None:
            raise ToolError(
                "DTMF digits must be 1-64 characters of 0-9, A-D, *, #, w, or W"
            )
        context.esl.send_dtmf(context.call_uuid, digits)
        return {"tool": SEND_DTMF_TOOL, "status": "ok"}

    @staticmethod
    def _execute_hangup(arguments: Mapping[str, Any]) -> dict[str, Any]:
        if arguments:
            raise ToolError(f"Unknown hangup argument: {sorted(arguments)[0]}")
        return {"tool": HANGUP_TOOL, "status": "ok", "finalize": True}

    def _execute_http_lookup(
        self, arguments: Mapping[str, Any], context: ToolContext
    ) -> dict[str, Any]:
        unknown = sorted(set(arguments) - {"endpoint", "params"})
        if unknown:
            raise ToolError(f"Unknown http_lookup argument: {unknown[0]}")
        policy = self.policy[HTTP_LOOKUP_TOOL]
        endpoint = arguments.get("endpoint")
        if not isinstance(endpoint, str) or endpoint not in policy["endpoints"]:
            raise ToolError(
                f"HTTP endpoint {endpoint!r} is not allowed by this Agent's policy"
            )
        raw_params = arguments.get("params", {})
        if not isinstance(raw_params, Mapping):
            raise ToolError("http_lookup params must be an object")
        if len(raw_params) > MAX_HTTP_PARAMS:
            raise ToolError(
                f"http_lookup params may contain at most {MAX_HTTP_PARAMS} entries"
            )
        params: dict[str, str] = {}
        for name, value in raw_params.items():
            if not isinstance(name, str) or ENDPOINT_NAME_PATTERN.fullmatch(name) is None:
                raise ToolError("http_lookup param names must be lowercase tokens")
            if (
                not isinstance(value, str)
                or len(value) > MAX_HTTP_PARAM_LENGTH
                or "\r" in value
                or "\n" in value
            ):
                raise ToolError(
                    f"http_lookup param {name} must be a single-line string of at "
                    f"most {MAX_HTTP_PARAM_LENGTH} characters"
                )
            params[name] = value
        url = self._render_endpoint(policy["endpoints"][endpoint], params)
        client = context.http or UrllibHttpClient(
            max_response_bytes=MAX_HTTP_LOOKUP_BYTES, allow_redirects=False
        )
        try:
            response = client.request(
                "GET",
                url,
                headers={"Accept": "application/json, text/plain"},
                timeout=policy["timeout_sec"],
            )
        except ProviderError as exc:
            raise ToolError(str(exc)) from exc
        body = response.body.decode("utf-8", "replace")[:MAX_HTTP_LOOKUP_BODY_CHARS]
        return {
            "tool": HTTP_LOOKUP_TOOL,
            "status": "ok" if 200 <= response.status < 300 else "error",
            "http_status": response.status,
            "body": body,
        }

    @staticmethod
    def _render_endpoint(template: str, params: Mapping[str, str]) -> str:
        fields = _template_fields(template)
        missing = [name for name in fields if name not in params]
        if missing:
            raise ToolError(f"missing http_lookup parameter: {missing[0]}")
        extra = sorted(set(params) - set(fields))
        if extra:
            raise ToolError(f"Unknown http_lookup parameter: {extra[0]}")
        output: list[str] = []
        for literal, field_name, _format_spec, _conversion in Formatter().parse(template):
            output.append(literal)
            if field_name is not None:
                output.append(quote(params[field_name], safe=""))
        return "".join(output)


__all__ = [
    "EXTENSION_STATUS_TOOL",
    "HANGUP_TOOL",
    "HTTP_LOOKUP_TOOL",
    "SEND_DTMF_TOOL",
    "TOOL_DEFINITIONS",
    "TRANSFER_TOOL",
    "VOICEMAIL_TOOL",
    "TelephonyTools",
    "ToolContext",
    "ToolDefinition",
    "ToolRegistry",
    "validate_tools_policy",
]
