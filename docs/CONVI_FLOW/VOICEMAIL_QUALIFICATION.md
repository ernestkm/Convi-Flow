# Voicemail qualification

**Developed By Ernest Manamela**

## What is already in place

- `mod_voicemail` is installed and loaded on the target host, and is persisted
  in `/etc/freeswitch/autoload_configs/modules.conf.xml` (backup:
  `modules.conf.xml.bak-conviflow`).
- The `voicemail` telephony tool is implemented. It sets
  `voicemail_profile_name`, `voicemail_domain_name`, and `voicemail_id` on the
  channel, then runs `uuid_transfer <uuid> voicemail inline`.
- The tool is policy-gated per Agent (`{"voicemail": {"mailboxes": ["1001"]}}`)
  and is not enabled anywhere by default.

## Current provisioning

- Domain: `hpbx01.hostedservices.cloud` (`domain_exists` returns `true`).
- User and mailbox: extension `1001` (`user_exists` returns `true`,
  `vm_boxcount` returns `0`).
- Extension `1001` is not currently registered (`sofia_contact` returns
  `error/user_not_registered`). Leaving a voicemail does not require the phone
  to be registered; only the mailbox must exist.

ISPConfig manages DNS and web hosting and is not the place to create PBX
directory entries. The domain and mailbox above were created on the PBX side.

## What remains

A live deposit test: place one call, let the Agent transfer it to voicemail for
`1001`, leave a short message, confirm `vm_boxcount` increases, play it back,
and delete it. This needs a test call window and an approved caller/extension.

## Information I need from you

- Whether a test call may be originated, and from which extension or trunk.
- A time window when a test call is acceptable.

## Qualification evidence (2026-12-23)

- `vm_inject 1001@hpbx01.hostedservices.cloud <sound>` returned `+OK`;
  `vm_boxcount` went from `0` to `1`; `vm_list` showed the message; deleting it
  by UUID returned the count to `0` with no files left in the mailbox directory.
- A synthetic `null/null` channel was given the tool's channel variables and
  transferred with `uuid_transfer <uuid> voicemail inline`. FreeSWITCH logged
  `Transfer null/null to inline[voicemail@default]`, `EXECUTE voicemail()`, and
  played the unavailable greeting. The channel was killed during the greeting,
  so this path did not deposit a message.
- A real caller (registered extension `1002`) reached the `1001` voicemail flow
  and recorded a 60-second message. The caller hung up before the save step, so
  `vm_boxcount` stayed `0` and the recording was left as an orphan file
  (`msg_a7a32aac-...wav`) instead of a mailbox message.
- A second real call produced another valid recording (26.2 s, 8 kHz mono WAV;
  the first was 60.4 s). Both files exist under the `1001` storage directory,
  but `vm_boxcount` still reports `0`.
- Root cause: the FusionPBX dialplan runs its own Lua voicemail application
  (`lua(app.lua voicemail)`), while `vm_boxcount`/`vm_list` read mod_voicemail's
  separate SQLite index. The files are shared, the message index is not.
- Consequence: confirm messages in the FusionPBX UI or by dialing `*98` from a
  registered extension. The current `voicemail` tool invokes mod_voicemail
  directly, so it may not appear in FusionPBX's mailbox view. Align it with the
  PBX voicemail destination before relying on it in production.

## Test procedure once provisioned

1. Enable `voicemail` in the test Agent's tools policy with that mailbox.
2. Place one test call, ask the agent to leave a message, and speak a short
   test sentence.
3. Confirm the mailbox has one new message with `vm_boxcount` or FusionPBX.
4. Play it back, then delete the test message.
5. Remove the test Agent policy or set it back to disabled.

## Evidence and cleanup

- Capture the `vm_boxcount` output before and after, plus redacted log lines.
- Delete the test message and, if a temporary directory entry was approved,
  restore the previous directory files.
- Do not record or commit caller audio.
