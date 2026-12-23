# Voicemail qualification

**Developed By Ernest Manamela**

## What is already in place

- The `voicemail` telephony tool transfers the call to a PBX voicemail
  destination:
  `{"voicemail": {"extension": "*991001", "mailbox": "1001", "dialplan": "XML", "context": "hpbx01.hostedservices.cloud"}}`.
  FusionPBX's `*99<extension>` feature code goes straight to that mailbox
  instead of ringing the phone first; dialing the bare extension rings it until
  the no-answer timeout. The model may pass either the feature-code destination
  or the mailbox as its optional `extension` argument; both must match the
  policy. `dialplan` and `context` are optional; when omitted,
  the channel's current dialplan context is used. The tool is policy-gated per
  Agent and is not enabled anywhere by default.
- `mod_voicemail` is installed and loaded on the target host (persisted in
  `/etc/freeswitch/autoload_configs/modules.conf.xml`, backup:
  `modules.conf.xml.bak-conviflow`). Its `vm_*` APIs are useful for mailbox
  inspection, but the tool no longer invokes its application directly.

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

A live test of the `*99<extension>` path: place one call, ask the Agent to leave
a message for `1001`, leave a short message, and confirm it appears in the
FusionPBX voicemail view (or via `*98`). This needs a test call window and an
approved caller/extension.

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
- FusionPBX confirmed the message in its voicemail view.
- The `voicemail` tool was then changed to transfer to the PBX voicemail
  destination instead of invoking mod_voicemail directly, so messages land in
  FusionPBX's mailbox index. The inline evidence above documents why.

## Test procedure

1. Enable `voicemail` in the test Agent's tools policy with extension `*991001`
   (and the domain as context if the call's context differs).
2. Place one test call, ask the agent to leave a message, and speak a short
   test sentence.
3. Confirm the message appears in the FusionPBX voicemail view (`*98` from
   extension 1002 also works).
4. Remove the test message and the test Agent policy.

## Evidence and cleanup

- Capture the FusionPBX voicemail view (or `*98` confirmation) and redacted log
  lines.
- Delete the test message afterwards; keep or delete test recordings
  deliberately.
- Do not commit caller audio.
