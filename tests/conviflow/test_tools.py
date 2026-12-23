# Developed By Ernest Manamela
"""Bounded telephony tool registry and policy tests."""

from __future__ import annotations

import unittest

from conviflow.errors import ConfigError, ToolError
from conviflow.freeswitch.esl import ExtensionStatus
from conviflow.tools import (
    EXTENSION_STATUS_TOOL,
    TRANSFER_TOOL,
    VOICEMAIL_TOOL,
    ToolContext,
    ToolRegistry,
    validate_tools_policy,
)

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
        self.voicemails: list[tuple[str, str, str, str]] = []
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

    def voicemail(
        self,
        call_uuid: str,
        mailbox: str,
        domain: str,
        *,
        profile: str = "default",
    ) -> None:
        if self.error is not None:
            raise self.error
        self.voicemails.append((call_uuid, mailbox, domain, profile))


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

    def test_voicemail_policy_normalizes(self) -> None:
        self.assertEqual(
            validate_tools_policy(
                {"voicemail": {"mailboxes": ["1001"], "profile": "default"}}
            ),
            {"voicemail": {"mode": "selected", "mailboxes": ["1001"], "profile": "default"}},
        )

    def test_voicemail_policy_rejects_invalid_options(self) -> None:
        cases = [
            ({"mode": "always"}, "mode"),
            ({"mailboxes": "1001"}, "mailboxes"),
            ({"mailboxes": ["1001", "1001"]}, "duplicate"),
            ({"mailboxes": ["bad mailbox"]}, "mailbox"),
            ({"profile": "bad profile"}, "profile"),
            ({"prefix": "9"}, "Unknown voicemail option"),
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

    def test_extension_status_returns_registration(self) -> None:
        telephony = FakeTelephony()
        registry = ToolRegistry({EXTENSION_STATUS_TOOL: {}})
        result = registry.execute(
            "extension_status", {"extension": "1001"}, context(telephony)
        )
        self.assertEqual(telephony.status_lookups, [("1001", DOMAIN, None)])
        self.assertTrue(result["registered"])
        self.assertEqual(result["contact"], "sip:1001@10.0.0.5")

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

    def test_voicemail_executes_allowed_mailbox(self) -> None:
        telephony = FakeTelephony()
        registry = ToolRegistry(
            {VOICEMAIL_TOOL: {"mailboxes": ["1001"], "profile": "default"}}
        )
        result = registry.execute("voicemail", {"mailbox": "1001"}, context(telephony))
        self.assertEqual(
            telephony.voicemails, [(CALL_UUID, "1001", DOMAIN, "default")]
        )
        self.assertTrue(result["handoff"])

    def test_voicemail_rejects_mailbox_outside_policy(self) -> None:
        telephony = FakeTelephony()
        registry = ToolRegistry({VOICEMAIL_TOOL: {"mailboxes": ["1001"]}})
        with self.assertRaisesRegex(ToolError, "not allowed"):
            registry.execute("voicemail", {"mailbox": "1002"}, context(telephony))
        self.assertEqual(telephony.voicemails, [])

    def test_voicemail_requires_a_domain(self) -> None:
        registry = ToolRegistry({VOICEMAIL_TOOL: {"mode": "any"}})
        with self.assertRaisesRegex(ToolError, "domain"):
            registry.execute(
                "voicemail",
                {"mailbox": "1001"},
                ToolContext(esl=FakeTelephony(), call_uuid=CALL_UUID, domain=""),
            )

    def test_voicemail_rejects_invalid_arguments(self) -> None:
        registry = ToolRegistry({VOICEMAIL_TOOL: {"mode": "any"}})
        for arguments, message in (
            ({}, "mailbox"),
            ({"mailbox": ""}, "mailbox"),
            ({"mailbox": "1001\r\napi status"}, "mailbox"),
            ({"mailbox": "1001", "extension": "1002"}, "Unknown voicemail argument"),
        ):
            with self.subTest(arguments=arguments):
                with self.assertRaisesRegex(ToolError, message):
                    registry.execute("voicemail", arguments, context(FakeTelephony()))

    def test_esl_errors_propagate(self) -> None:
        telephony = FakeTelephony(error=ToolError("FreeSWITCH failed"))
        registry = ToolRegistry({EXTENSION_STATUS_TOOL: {}})
        with self.assertRaisesRegex(ToolError, "FreeSWITCH failed"):
            registry.execute("extension_status", {"extension": "1001"}, context(telephony))


if __name__ == "__main__":
    unittest.main()
