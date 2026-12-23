# Developed By Ernest Manamela
"""Bounded telephony tool registry and policy tests."""

from __future__ import annotations

import unittest

from conviflow.errors import ConfigError, ProviderError, ToolError
from conviflow.freeswitch.esl import ExtensionStatus
from conviflow.http import HttpResponse
from conviflow.tools import (
    EXTENSION_STATUS_TOOL,
    HANGUP_TOOL,
    HTTP_LOOKUP_TOOL,
    SEND_DTMF_TOOL,
    TRANSFER_TOOL,
    VOICEMAIL_TOOL,
    ToolContext,
    ToolRegistry,
    validate_tools_policy,
)

from .fakes import FakeHttpClient

CALL_UUID = "6d5649b7-badf-47da-befd-5c56e1d06fb7"
DOMAIN = "pbx.example.test"


class FakeTelephony:
    """Records ESL calls made by the tool registry."""

    def __init__(
        self,
        status: ExtensionStatus | None = None,
        error: Exception | None = None,
    ) -> None:
        self.transfers: list[tuple[str, str, str, str | None, str | None]] = []
        self.dtmf: list[tuple[str, str]] = []
        self.status_lookups: list[tuple[str, str, str | None]] = []
        self.status = status or ExtensionStatus(
            extension="1001",
            domain=DOMAIN,
            contact="sip:1001@10.0.0.5",
            registered=True,
        )
        self.error = error

    def transfer(
        self,
        call_uuid: str,
        destination: str,
        *,
        leg: str = "aleg",
        dialplan: str | None = None,
        context: str | None = None,
    ) -> None:
        if self.error is not None:
            raise self.error
        self.transfers.append((call_uuid, destination, leg, dialplan, context))

    def extension_status(
        self, extension: str, domain: str, *, profile: str | None = None
    ) -> ExtensionStatus:
        if self.error is not None:
            raise self.error
        self.status_lookups.append((extension, domain, profile))
        return self.status

    def send_dtmf(self, call_uuid: str, digits: str) -> None:
        if self.error is not None:
            raise self.error
        self.dtmf.append((call_uuid, digits))


def context(telephony: FakeTelephony) -> ToolContext:
    return ToolContext(esl=telephony, call_uuid=CALL_UUID, domain=DOMAIN)


class ToolsPolicyTests(unittest.TestCase):
    def test_empty_policy_is_valid(self) -> None:
        self.assertEqual(validate_tools_policy({}), {})
        self.assertEqual(validate_tools_policy(None), {})

    def test_transfer_policy_round_trips(self) -> None:
        policy = {"transfer": {"mode": "selected", "destinations": ["1001"]}}
        self.assertEqual(validate_tools_policy(policy), policy)

    def test_transfer_mode_defaults_to_selected(self) -> None:
        self.assertEqual(
            validate_tools_policy({"transfer": {"destinations": ["1001"]}}),
            {"transfer": {"mode": "selected", "destinations": ["1001"]}},
        )

    def test_extension_status_policy_is_an_empty_object(self) -> None:
        self.assertEqual(validate_tools_policy({"extension_status": {}}), {"extension_status": {}})

    def test_unknown_tool_is_rejected(self) -> None:
        with self.assertRaisesRegex(ConfigError, "Unknown tool"):
            validate_tools_policy({"dial": {}})

    def test_policy_must_be_an_object(self) -> None:
        with self.assertRaisesRegex(ConfigError, "object"):
            validate_tools_policy(["transfer"])

    def test_tool_options_must_be_an_object(self) -> None:
        with self.assertRaisesRegex(ConfigError, "object"):
            validate_tools_policy({"transfer": ["1001"]})

    def test_unknown_transfer_option_is_rejected(self) -> None:
        with self.assertRaisesRegex(ConfigError, "Unknown transfer option"):
            validate_tools_policy({"transfer": {"destinations": ["1001"], "prefix": "9"}})

    def test_invalid_transfer_mode_is_rejected(self) -> None:
        with self.assertRaisesRegex(ConfigError, "mode"):
            validate_tools_policy({"transfer": {"mode": "always"}})

    def test_destinations_must_be_a_list(self) -> None:
        with self.assertRaisesRegex(ConfigError, "destinations"):
            validate_tools_policy({"transfer": {"destinations": "1001"}})

    def test_duplicate_destinations_are_rejected(self) -> None:
        with self.assertRaisesRegex(ConfigError, "duplicate"):
            validate_tools_policy({"transfer": {"destinations": ["1001", "1001"]}})

    def test_invalid_destinations_are_rejected(self) -> None:
        for destination in ("", "has space", "1001\r\napi status", 1001, "x" * 65):
            with self.subTest(destination=destination):
                with self.assertRaisesRegex(ConfigError, "destination"):
                    validate_tools_policy({"transfer": {"destinations": [destination]}})

    def test_extension_status_rejects_options(self) -> None:
        with self.assertRaisesRegex(ConfigError, "Unknown extension_status option"):
            validate_tools_policy({"extension_status": {"profile": "internal"}})

    def test_transfer_require_registered_is_optional_and_typed(self) -> None:
        self.assertEqual(
            validate_tools_policy(
                {"transfer": {"destinations": ["1001"], "require_registered": True}}
            ),
            {
                "transfer": {
                    "mode": "selected",
                    "destinations": ["1001"],
                    "require_registered": True,
                }
            },
        )
        with self.assertRaisesRegex(ConfigError, "require_registered"):
            validate_tools_policy(
                {"transfer": {"destinations": ["1001"], "require_registered": "yes"}}
            )

    def test_hangup_policy_takes_no_options(self) -> None:
        self.assertEqual(validate_tools_policy({"hangup": {}}), {"hangup": {}})
        with self.assertRaisesRegex(ConfigError, "Unknown hangup option"):
            validate_tools_policy({"hangup": {"cause": "NORMAL_CLEARING"}})

    def test_send_dtmf_policy_takes_no_options(self) -> None:
        self.assertEqual(validate_tools_policy({"send_dtmf": {}}), {"send_dtmf": {}})
        with self.assertRaisesRegex(ConfigError, "Unknown send_dtmf option"):
            validate_tools_policy({"send_dtmf": {"max_digits": 4}})

    def test_voicemail_policy_normalizes(self) -> None:
        self.assertEqual(
            validate_tools_policy(
                {
                    "voicemail": {
                        "extension": "1001",
                        "dialplan": "XML",
                        "context": DOMAIN,
                    }
                }
            ),
            {
                "voicemail": {
                    "extension": "1001",
                    "dialplan": "XML",
                    "context": DOMAIN,
                }
            },
        )
        self.assertEqual(
            validate_tools_policy(
                {"voicemail": {"extension": "*991001", "mailbox": "1001"}}
            ),
            {"voicemail": {"extension": "*991001", "mailbox": "1001"}},
        )

    def test_http_lookup_policy_normalizes(self) -> None:
        self.assertEqual(
            validate_tools_policy(
                {
                    "http_lookup": {
                        "endpoints": {
                            "order_status": "https://api.example.test/orders/{order_id}"
                        }
                    }
                }
            ),
            {
                "http_lookup": {
                    "endpoints": {
                        "order_status": "https://api.example.test/orders/{order_id}"
                    },
                    "timeout_sec": 5.0,
                }
            },
        )

    def test_http_lookup_policy_rejects_invalid_options(self) -> None:
        cases = [
            ({}, "endpoints"),
            ({"endpoints": {}}, "endpoints"),
            ({"endpoints": ["https://api.example.test"]}, "endpoints"),
            ({"endpoints": {"Order-Status": "https://api.example.test"}}, "names"),
            ({"endpoints": {"lookup": "relative/{id}"}}, "absolute"),
            ({"endpoints": {"lookup": "ftp://api.example.test/{id}"}}, "absolute"),
            ({"endpoints": {"lookup": "https://user:pass@api.example.test/{id}"}}, "credentials"),
            ({"endpoints": {"lookup": "https://api.example.test/{id}#frag"}}, "fragments"),
            ({"endpoints": {"lookup": "https://api.example.test/{Order Id}"}}, "placeholder"),
            ({"endpoints": {"lookup": "https://api.example.test/{id}/{id}"}}, "repeat"),
            ({"endpoints": {"lookup": "https://api.example.test/{id:03d}"}}, "formats"),
            ({"endpoints": {"lookup": "https://api.example.test/{id"}}, "braces"),
            ({"endpoints": {"lookup": "https://api.example.test"}, "timeout_sec": 0}, "timeout"),
            ({"endpoints": {"lookup": "https://api.example.test"}, "timeout_sec": "fast"}, "timeout"),
            ({"endpoints": {"lookup": "https://api.example.test"}, "prefix": "x"}, "Unknown http_lookup option"),
        ]
        for options, message in cases:
            with self.subTest(options=options):
                with self.assertRaisesRegex(ConfigError, message):
                    validate_tools_policy({"http_lookup": options})

    def test_voicemail_policy_rejects_invalid_options(self) -> None:
        cases = [
            ({}, "extension"),
            ({"extension": ""}, "extension"),
            ({"extension": "bad extension"}, "extension"),
            ({"extension": "1001", "mailbox": "bad mailbox"}, "mailbox"),
            ({"extension": "1001", "dialplan": "bad dialplan"}, "dialplan"),
            ({"extension": "1001", "context": DOMAIN}, "dialplan"),
            ({"extension": "1001", "profile": "default"}, "Unknown voicemail option"),
        ]
        for options, message in cases:
            with self.subTest(options=options):
                with self.assertRaisesRegex(ConfigError, message):
                    validate_tools_policy({"voicemail": options})


class ToolRegistryTests(unittest.TestCase):
    def test_only_policy_tools_are_enabled(self) -> None:
        registry = ToolRegistry(
            {TRANSFER_TOOL: {"mode": "selected", "destinations": ["1001"]}}
        )
        self.assertEqual([definition.name for definition in registry.definitions()], ["transfer"])
        self.assertEqual(registry.enabled(), ("transfer",))

    def test_disabled_tool_cannot_execute(self) -> None:
        registry = ToolRegistry({})
        with self.assertRaisesRegex(ToolError, "not enabled"):
            registry.execute("transfer", {"destination": "1001"}, context(FakeTelephony()))

    def test_transfer_executes_allowed_destination(self) -> None:
        telephony = FakeTelephony()
        registry = ToolRegistry(
            {TRANSFER_TOOL: {"mode": "selected", "destinations": ["1001"]}}
        )
        result = registry.execute(
            "transfer", {"destination": "1001"}, context(telephony)
        )
        self.assertEqual(telephony.transfers, [(CALL_UUID, "1001", "aleg", None, None)])
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["destination"], "1001")

    def test_transfer_forwards_leg_and_dialplan(self) -> None:
        telephony = FakeTelephony()
        registry = ToolRegistry(
            {TRANSFER_TOOL: {"mode": "selected", "destinations": ["1001"]}}
        )
        registry.execute(
            "transfer",
            {"destination": "1001", "leg": "both", "dialplan": "XML", "context": DOMAIN},
            context(telephony),
        )
        self.assertEqual(telephony.transfers, [(CALL_UUID, "1001", "both", "XML", DOMAIN)])

    def test_transfer_rejects_destination_outside_policy(self) -> None:
        telephony = FakeTelephony()
        registry = ToolRegistry(
            {TRANSFER_TOOL: {"mode": "selected", "destinations": ["1001"]}}
        )
        with self.assertRaisesRegex(ToolError, "not allowed"):
            registry.execute("transfer", {"destination": "1002"}, context(telephony))
        self.assertEqual(telephony.transfers, [])

    def test_transfer_any_mode_allows_any_valid_destination(self) -> None:
        telephony = FakeTelephony()
        registry = ToolRegistry({TRANSFER_TOOL: {"mode": "any"}})
        registry.execute("transfer", {"destination": "1002"}, context(telephony))
        self.assertEqual(telephony.transfers, [(CALL_UUID, "1002", "aleg", None, None)])

    def test_transfer_rejects_invalid_arguments(self) -> None:
        registry = ToolRegistry({TRANSFER_TOOL: {"mode": "any"}})
        for arguments, message in (
            ({}, "destination"),
            ({"destination": 1001}, "destination"),
            ({"destination": "1001\r\napi status"}, "destination"),
            ({"destination": "1001", "leg": "side"}, "leg"),
            ({"destination": "1001", "context": DOMAIN}, "dialplan"),
            ({"destination": "1001", "extra": True}, "Unknown transfer argument"),
        ):
            with self.subTest(arguments=arguments):
                with self.assertRaisesRegex(ToolError, message):
                    registry.execute("transfer", arguments, context(FakeTelephony()))

    def test_transfer_can_require_a_registered_destination(self) -> None:
        telephony = FakeTelephony()
        registry = ToolRegistry(
            {
                TRANSFER_TOOL: {
                    "destinations": ["1001"],
                    "require_registered": True,
                }
            }
        )
        registry.execute("transfer", {"destination": "1001"}, context(telephony))
        self.assertEqual(telephony.status_lookups, [("1001", DOMAIN, None)])
        self.assertEqual(len(telephony.transfers), 1)

        unregistered = FakeTelephony(
            status=ExtensionStatus(
                extension="1001", domain=DOMAIN, contact="", registered=False
            )
        )
        with self.assertRaisesRegex(ToolError, "not registered"):
            registry.execute("transfer", {"destination": "1001"}, context(unregistered))
        self.assertEqual(unregistered.transfers, [])

        with self.assertRaisesRegex(ToolError, "domain"):
            registry.execute(
                "transfer",
                {"destination": "1001"},
                ToolContext(esl=FakeTelephony(), call_uuid=CALL_UUID, domain=""),
            )

    def test_hangup_requests_finalization(self) -> None:
        registry = ToolRegistry({HANGUP_TOOL: {}})
        result = registry.execute("hangup", {}, context(FakeTelephony()))
        self.assertTrue(result["finalize"])
        with self.assertRaisesRegex(ToolError, "Unknown hangup argument"):
            registry.execute("hangup", {"cause": "NORMAL"}, context(FakeTelephony()))

    def test_extension_status_returns_registration(self) -> None:
        telephony = FakeTelephony()
        registry = ToolRegistry({EXTENSION_STATUS_TOOL: {}})
        result = registry.execute(
            "extension_status", {"extension": "1001"}, context(telephony)
        )
        self.assertEqual(telephony.status_lookups, [("1001", DOMAIN, None)])
        self.assertTrue(result["registered"])
        self.assertEqual(result["contact"], "sip:1001@10.0.0.5")

    def test_extension_status_ignores_spaces_in_spoken_numbers(self) -> None:
        telephony = FakeTelephony()
        registry = ToolRegistry({EXTENSION_STATUS_TOOL: {}})
        registry.execute("extension_status", {"extension": "1 001"}, context(telephony))
        self.assertEqual(telephony.status_lookups, [("1001", DOMAIN, None)])

    def test_extension_status_reports_unregistered(self) -> None:
        telephony = FakeTelephony(
            status=ExtensionStatus(
                extension="1002", domain=DOMAIN, contact="", registered=False
            )
        )
        registry = ToolRegistry({EXTENSION_STATUS_TOOL: {}})
        result = registry.execute(
            "extension_status", {"extension": "1002", "profile": "internal"},
            context(telephony),
        )
        self.assertFalse(result["registered"])
        self.assertEqual(telephony.status_lookups, [("1002", DOMAIN, "internal")])

    def test_extension_status_rejects_invalid_arguments(self) -> None:
        registry = ToolRegistry({EXTENSION_STATUS_TOOL: {}})
        for arguments, message in (
            ({}, "extension"),
            ({"extension": ""}, "extension"),
            ({"extension": "1001\r\napi status"}, "extension"),
            ({"extension": "1001", "profile": "bad profile"}, "profile"),
            ({"extension": "1001", "leg": "both"}, "Unknown extension_status argument"),
        ):
            with self.subTest(arguments=arguments):
                with self.assertRaisesRegex(ToolError, message):
                    registry.execute("extension_status", arguments, context(FakeTelephony()))

    def test_voicemail_transfers_to_the_configured_destination(self) -> None:
        telephony = FakeTelephony()
        registry = ToolRegistry(
            {
                VOICEMAIL_TOOL: {
                    "extension": "1001",
                    "dialplan": "XML",
                    "context": DOMAIN,
                }
            }
        )
        result = registry.execute("voicemail", {}, context(telephony))
        self.assertEqual(
            telephony.transfers, [(CALL_UUID, "1001", "aleg", "XML", DOMAIN)]
        )
        self.assertTrue(result["handoff"])
        self.assertEqual(result["destination"], "1001")

    def test_voicemail_accepts_the_configured_extension_or_mailbox(self) -> None:
        registry = ToolRegistry(
            {VOICEMAIL_TOOL: {"extension": "*991001", "mailbox": "1001"}}
        )
        for requested in ("*991001", "1001"):
            telephony = FakeTelephony()
            registry.execute("voicemail", {"extension": requested}, context(telephony))
            self.assertEqual(
                telephony.transfers, [(CALL_UUID, "*991001", "aleg", None, None)]
            )
        with self.assertRaisesRegex(ToolError, "not allowed"):
            registry.execute("voicemail", {"extension": "1002"}, context(FakeTelephony()))
        with self.assertRaisesRegex(ToolError, "Unknown voicemail argument"):
            registry.execute("voicemail", {"mailbox": "1001"}, context(FakeTelephony()))

    def test_send_dtmf_executes_and_validates(self) -> None:
        telephony = FakeTelephony()
        registry = ToolRegistry({SEND_DTMF_TOOL: {}})
        registry.execute("send_dtmf", {"digits": "12#w"}, context(telephony))
        self.assertEqual(telephony.dtmf, [(CALL_UUID, "12#w")])
        for arguments, message in (
            ({}, "DTMF"),
            ({"digits": ""}, "DTMF"),
            ({"digits": "12\r\napi status"}, "DTMF"),
            ({"digits": "x"}, "DTMF"),
            ({"digits": "1", "count": 2}, "Unknown send_dtmf argument"),
        ):
            with self.subTest(arguments=arguments):
                with self.assertRaisesRegex(ToolError, message):
                    registry.execute("send_dtmf", arguments, context(telephony))

    def http_context(self, http: FakeHttpClient) -> ToolContext:
        return ToolContext(
            esl=FakeTelephony(), call_uuid=CALL_UUID, domain=DOMAIN, http=http
        )

    def test_http_lookup_renders_the_template_and_returns_the_body(self) -> None:
        http = FakeHttpClient(
            [HttpResponse(200, {"content-type": "application/json"}, b'{"status":"shipped"}')]
        )
        registry = ToolRegistry(
            {
                HTTP_LOOKUP_TOOL: {
                    "endpoints": {
                        "order_status": "https://api.example.test/orders/{order_id}?q={query}"
                    },
                    "timeout_sec": 2.5,
                }
            }
        )
        result = registry.execute(
            "http_lookup",
            {
                "endpoint": "order_status",
                "params": {"order_id": "A 1/2", "query": "late"},
            },
            self.http_context(http),
        )

        self.assertEqual(
            http.calls[0]["url"],
            "https://api.example.test/orders/A%201%2F2?q=late",
        )
        self.assertEqual(http.calls[0]["method"], "GET")
        self.assertEqual(http.calls[0]["timeout"], 2.5)
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["http_status"], 200)
        self.assertEqual(result["body"], '{"status":"shipped"}')

    def test_http_lookup_reports_http_and_transport_failures(self) -> None:
        registry = ToolRegistry(
            {HTTP_LOOKUP_TOOL: {"endpoints": {"lookup": "https://api.example.test/items"}}}
        )
        http = FakeHttpClient(
            [
                HttpResponse(404, {}, b"missing"),
                ProviderError("Upstream request failed"),
            ]
        )
        not_found = registry.execute(
            "http_lookup", {"endpoint": "lookup"}, self.http_context(http)
        )
        self.assertEqual(not_found["status"], "error")
        self.assertEqual(not_found["http_status"], 404)
        with self.assertRaisesRegex(ToolError, "Upstream request failed"):
            registry.execute("http_lookup", {"endpoint": "lookup"}, self.http_context(http))

    def test_http_lookup_bounds_and_validates_arguments(self) -> None:
        registry = ToolRegistry(
            {HTTP_LOOKUP_TOOL: {"endpoints": {"lookup": "https://api.example.test/{item}"}}}
        )
        http = FakeHttpClient([HttpResponse(200, {}, b"x" * 9000)])
        with self.assertRaisesRegex(ToolError, "not allowed"):
            registry.execute(
                "http_lookup", {"endpoint": "missing"}, self.http_context(http)
            )
        with self.assertRaisesRegex(ToolError, "missing http_lookup parameter"):
            registry.execute("http_lookup", {"endpoint": "lookup"}, self.http_context(http))
        with self.assertRaisesRegex(ToolError, "Unknown http_lookup parameter"):
            registry.execute(
                "http_lookup",
                {"endpoint": "lookup", "params": {"item": "1", "extra": "2"}},
                self.http_context(http),
            )
        with self.assertRaisesRegex(ToolError, "single-line"):
            registry.execute(
                "http_lookup",
                {"endpoint": "lookup", "params": {"item": "1\r\napi status"}},
                self.http_context(http),
            )
        with self.assertRaisesRegex(ToolError, "at most"):
            registry.execute(
                "http_lookup",
                {"endpoint": "lookup", "params": {"item": "x" * 257}},
                self.http_context(http),
            )
        with self.assertRaisesRegex(ToolError, "Unknown http_lookup argument"):
            registry.execute(
                "http_lookup",
                {"endpoint": "lookup", "url": "https://elsewhere.invalid"},
                self.http_context(http),
            )
        result = registry.execute(
            "http_lookup",
            {"endpoint": "lookup", "params": {"item": "1"}},
            self.http_context(http),
        )
        self.assertEqual(len(result["body"]), 4000)

    def test_esl_errors_propagate(self) -> None:
        telephony = FakeTelephony(error=ToolError("FreeSWITCH failed"))
        registry = ToolRegistry({EXTENSION_STATUS_TOOL: {}})
        with self.assertRaisesRegex(ToolError, "FreeSWITCH failed"):
            registry.execute("extension_status", {"extension": "1001"}, context(telephony))


if __name__ == "__main__":
    unittest.main()
