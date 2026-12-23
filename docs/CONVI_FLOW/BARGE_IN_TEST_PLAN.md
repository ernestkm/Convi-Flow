# Barge-in test plan

**Developed By Ernest Manamela**

> Barge-in is implemented and covered by automated tests, but it is disabled in
> every shipped configuration. Enabling it on a live system is a separate,
> reversible configuration change and needs a short real-call qualification.

## Current state

- `CallSession.handle_audio` detects sustained caller speech while agent audio
  is playing, sends `killAudio`, drops queued speech, and keeps the caller's
  audio for normal utterance processing.
- Detection requires energy above `conversation.energy_threshold` for at least
  `conversation.barge_in_min_speech_ms`.
- `conversation.barge_in_enabled` defaults to `false`; no live configuration in
  this repository enables it.

## Configuration to test

```yaml
conversation:
  barge_in_enabled: true
  barge_in_min_speech_ms: 500
```

Keep `energy_threshold` at its current tuned value. Apply the change through the
reviewed Admin UI configuration path (validate, atomic write, controlled
restart) or a deliberate local edit followed by an approved restart.

## Target status

On 2026-12-23 the values above were applied to the target configuration
(`/etc/convi-flow/convi-flow.yaml`, backup
`convi-flow.yaml.bak-bargein`) and `convi-flow.service` was restarted cleanly
with zero active calls. The real-call cases below are still outstanding.

## Prerequisites

- One test extension and one test caller, with no production traffic.
- The agent's playback must be long enough to interrupt (ask for a multi-sentence
  answer or play a long greeting).
- Note the current `barge_in_enabled` value so rollback is exact.
- Do not record caller audio. Capture only timestamps, configuration values, and
  redacted log lines.

## Test cases

| # | Scenario | Expected |
| --- | --- | --- |
| 1 | Caller is silent while the agent speaks | Playback completes; no `killAudio`; reply is not lost. |
| 2 | Short cough/noise below the energy threshold | No interruption; playback continues. |
| 3 | Caller speaks continuously for >= 500 ms over the agent | Agent audio stops promptly; queued speech is discarded; the caller's utterance is transcribed and answered. |
| 4 | Caller interrupts twice in one call | Both interruptions stop playback; no stale reply is spoken afterwards. |
| 5 | Caller does not speak after an interruption | No-input watchdog still reprompts and eventually ends the call. |
| 6 | Agent finishes normally | No behavior change from the current half-duplex loop. |
| 7 | Hang up during playback | Call ends cleanly with no stuck speech worker or ESL command. |

## Evidence to collect

- The applied configuration values (`barge_in_enabled`, `barge_in_min_speech_ms`,
  `energy_threshold`).
- For each case: start/end time, whether playback stopped, whether the next
  reply was the caller's answer (not the interrupted one).
- Redacted service log lines around `Transcript ready` and any `kill_audio`
  activity. Never paste credentials or caller content.
- Any self-interruption (the agent's own audio triggering barge-in), which is
  the main risk without echo cancellation.

## Acceptance criteria

- Cases 3, 4, 5, and 7 pass on a real call.
- No self-interruption in at least three consecutive normal calls.
- No increase in failed or empty transcriptions after the change.

## Rollback

Set `barge_in_enabled: false` and restart the service through the approved
process. No data migration or cleanup is involved.
