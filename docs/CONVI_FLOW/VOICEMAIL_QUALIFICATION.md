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
