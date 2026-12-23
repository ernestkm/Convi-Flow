# Outbound calling and campaign dialing

**Developed By Ernest Manamela**

## Why VICIdial appears in the gap analysis

The upstream project integrates with VICIdial, a predictive dialer from a
different PBX ecosystem. Convi-Flow targets FreeSWITCH/FusionPBX and does not
use VICIdial, so that specific integration should be skipped. The underlying
capability can still be described in FreeSWITCH terms.

## What "outbound" can mean

Pick one or more; they have very different sizes.

### 1. Click-to-call / agent-initiated callback (S-M)

An operator or Agent asks the engine to call a number and connect it to a
destination (an extension, a queue, or the AI agent).

Needs: a SIP trunk/gateway, an outbound route/context, a caller ID, and an
allowlist of permitted destinations.

### 2. Scheduled callbacks and reminders (M)

Store a callback request (number, time, reason, consent) and originate it when
due. Needs a scheduler, retry policy, and a disposition store. The existing
SQLite operator database can hold it.

### 3. Campaign dialing (L-XL)

Lists, pacing, retries, dispositions, agent availability, DNC handling, and
reporting. This is a product on its own; VICIdial is one implementation of it.

## Requirements before any outbound work

- **Trunk**: the FreeSWITCH gateway name and outbound route/context.
- **Caller ID(s)**: which number(s) may be presented.
- **Allowlist**: countries/prefixes the engine may dial, and a per-call cap.
- **Consent/DNC**: how numbers were obtained and how opt-outs are honored.
- **Recording/legal**: whether calls are recorded and what announcement is
  required in each jurisdiction.
- **Data source**: where the numbers and campaign state come from.
- **Failure handling**: busy, no answer, retries, and concurrency limits.

## Recommendation

Start with option 1 (click-to-call) only after a trunk and outbound route exist,
then add option 2 if callbacks are needed. Skip VICIdial entirely and treat
option 3 as a separate product decision. FusionPBX manages trunks and outbound
routes; ISPConfig is only DNS/web hosting and is not involved in dialing.
