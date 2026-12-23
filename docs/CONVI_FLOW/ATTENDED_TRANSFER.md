# Attended transfer options

**Developed By Ernest Manamela**

## What Convi-Flow already does

- `transfer` uses `uuid_transfer` (blind transfer) with optional `-bleg`/`-both`
  and dialplan/context.
- With `require_registered: true`, the engine checks `sofia_contact` first and
  refuses to transfer to an unregistered destination.
- `voicemail` and `hangup` are also available as bounded tools.

## Why a true attended transfer is not in the engine today

An attended transfer means: put the caller on hold, call the destination, talk
to the person who answers, then connect the two parties. Convi-Flow has exactly
one media leg per call. A consultation leg would need a second channel, its own
media handling, and a bridge/mix step. That is a large architectural change
(L-XL) and duplicates a PBX feature.

## Options

### Option 1 - PBX feature code (recommended)

Leave the transfer to FusionPBX/FreeSWITCH:

1. Create or identify an attended-transfer feature code or operator queue.
2. Add it as an allowed destination in the Agent's transfer policy.
3. The Agent transfers the caller there; the PBX handles consultation.

This needs only the feature code, dialplan, and context from you. It works
today with the existing `transfer` tool. FusionPBX can do this; ISPConfig cannot.

For the supplied `*4` feature code, an Agent policy would be:

```json
{"transfer": {"mode": "selected", "destinations": ["*4"]}}
```

and the model would call `transfer` with `destination: "*4"`, `dialplan: "XML"`,
and the domain as `context` (for example
`hpbx01.hostedservices.cloud`). Confirm the feature code and context in
FusionPBX before enabling it.

### Option 2 - Semi-attended (available now)

Check that the destination is registered, then blind transfer:

```json
{"transfer": {"mode": "selected", "destinations": ["1001"], "require_registered": true}}
```

This prevents transferring to a dead extension but does not let the Agent speak
to the destination first.

### Option 3 - Full attended transfer in the engine

Would require a second originated leg, media for both legs, DTMF or speech
control of the consultation, and a bridge. Only worth doing if the PBX has no
suitable feature code and the product requires it.

## What I need from you

- For Option 1: the feature code or queue extension, dialplan, and context.
- For Option 2: nothing; it is already implemented.
- For Option 3: an explicit scope decision, since it is a large change.
