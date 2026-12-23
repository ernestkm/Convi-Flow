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

## What is missing for an end-to-end test

FreeSWITCH needs a **domain** and a **mailbox/user** in its directory before a
message can be deposited. This host currently has no provisioned domain or
mailbox, so the tool cannot be qualified with a real call yet.

ISPConfig manages DNS and web hosting; it cannot create a FreeSWITCH domain or
mailbox. DNS for `hostedservices.co.za` may already point at the PBX, but the
PBX directory entry is the missing piece.

## Two ways to provide it

### Option A - FusionPBX (recommended)

In FusionPBX, on the domain that terminates the calls:

1. Create or confirm a test extension, for example `1001`.
2. Enable voicemail for that extension and confirm the voicemail profile
   (`default` unless changed).
3. Tell me the domain name, the mailbox extension, and a test window.

This uses the normal PBX data model and is easy to remove afterwards.

### Option B - No FusionPBX access

I can prepare a minimal FreeSWITCH directory snippet (domain + user with
`mailbox`, `vm-password`, and `vm-email-all-messages`) for review. Installing it
changes PBX authentication/routing data, so it needs explicit approval and a
rollback copy first. ISPConfig alone is not sufficient.

## Information I need from you

- PBX domain name (for example `hostedservices.co.za` or the SIP domain).
- Test mailbox extension and voicemail profile.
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
