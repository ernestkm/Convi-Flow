# Convi-Flow media test route (FusionPBX)

**Developed By Ernest Manamela**

> Test-only dialplan. It connects a local extension to the Convi-Flow media
> listener so tools and barge-in can be exercised. Do not expose it publicly.

## What the route does

Dialing `7001` in the domain context answers the call, starts
`mod_audio_fork` toward the loopback media listener, and keeps media flowing
with endless silence:

```xml
<extension name="convi-test" continue="">
  <condition field="destination_number" expression="^7001$">
    <action application="set" data="api_on_answer=uuid_audio_fork ${uuid} start ws://127.0.0.1:8091/audio mixed 16000 conviflow {&quot;callUuid&quot;:&quot;${uuid}&quot;} true true 16000"/>
    <action application="answer" data=""/>
    <action application="endless_playback" data="silence_stream://-1"/>
  </condition>
</extension>
```

The Agent is selected by `operator.default_agent_slug` unless the media URL
carries `?agent=<slug>`.

## Creating it in FusionPBX

The supported path is the FusionPBX UI: create a dialplan in the domain
`hpbx01.hostedservices.cloud` with number `7001`, order below the voicemail
catch-all (the deployed value is `100`), enabled, and the three actions above.
Set `hostname` to NULL/empty and keep `dialplan_continue` false.

If the rows are created directly in the FusionPBX PostgreSQL database, the
dialplan cache must be flushed afterwards. With `cache.method = file` the cache
lives in `/var/cache/fusionpbx`; remove `dialplan.<domain>` (and
`dialplan.default` if present) and the next call regenerates it from the
database.

## Verification

```text
fs_cli -x 'originate {ignore_early_media=true,origination_caller_id_number=7001}loopback/7001/hpbx01.hostedservices.cloud &park()'
```

A successful route returns `+OK <uuid>` and Convi-Flow logs
`Accepted media WebSocket`. From a registered phone, dial `7001` instead and talk
to the Agent. Hang up to end the session.

## Rollback

Delete the `convi-test` dialplan and its detail rows for the domain, flush
`/var/cache/fusionpbx/dialplan.<domain>`, and confirm `7001` no longer returns
`+OK`. No Convi-Flow configuration changes are required for rollback.
