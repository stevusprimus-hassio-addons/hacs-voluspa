# Voluspa for Home Assistant

[![Open Voluspa in HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=stevusprimus-hassio-addons&repository=hacs-voluspa&category=integration)

Run camera recognition from Home Assistant's action editor. The [Voluspa app](https://github.com/stevusprimus-hassio-addons/app-voluspa) manages faces, camera access, capture timing and recognition. This custom integration stores the connection once and gives automations three native actions. It never operates a lock, speaks or sends notifications on its own.

## Install

1. Start Voluspa 0.6.4 or newer. In its configuration, set an API key and allow the cameras you want to use.
2. On Home Assistant 2026.12 or newer, open **HACS → ⋮ → Custom repositories**. Add `https://github.com/stevusprimus-hassio-addons/hacs-voluspa` with type **Integration**. Find Voluspa, select **Download** and restart Home Assistant.
3. Open **Settings → Devices & services → Add integration → Voluspa**. Check the suggested server address and enter the app API key without the Bearer prefix. No picture is taken during setup.
4. If needed, use the app slug with underscores replaced by hyphens, for example `http://local-voluspa:8787` for local development or `http://cdcaa8fd-voluspa:8787` for Edge. Use plain HTTP only on the private Supervisor network. Never enter an Ingress URL. Keep the key and Home Assistant backups private.
5. In Voluspa, create a recognition profile such as `front_door`. Version 0.6.6 and later supply profile suggestions on the next connectivity refresh (every minute). On 0.6.4 type the profile ID manually.

One server is supported. Use **Reconfigure** to change the URL or rotate the key. If the integration replaces a REST automation, disable the old trigger before enabling its replacement to avoid duplicate calls.

## Observe motion

Replace the motion entity and profile with your own. The session stops on recognition or keeps the best unknown frame. The response is an acknowledgment with an event ID. The final result arrives later.

```yaml
alias: Observe front door motion
triggers:
  - trigger: state
    entity_id: binary_sensor.front_door_motion
    from: "off"
    to: "on"
actions:
  - action: voluspa.start_session
    data:
      profile: front_door
    response_variable: session
mode: single
```

| Action | Inputs | Response |
| --- | --- | --- |
| `voluspa.start_session` | Either `profile` or `camera`. With a camera, optionally set `initial_delay` (0–60 seconds), `interval` (1–60 seconds), `max_attempts` (1–60). Defaults are 2, 2 and 10. | Session ID, event ID, request ID and merge status |
| `voluspa.recognize` | `camera` for one snapshot | Event ID and request ID |
| `voluspa.get_result` | `event_id` from either action. Set a response variable. | Current event, including pending status or final faces |

Both capture actions accept an optional `request_id`. Reuse it for retries of the same request. Otherwise a new ID is generated. Camera analysis uses the configured provider and can incur AWS charges.

## Results and diagnostics

Listen for the app's existing `voluspa_result` event. Filter by source camera and profile and correlate by event ID. Deduplicate retries. Sessions report `recognized`, `unknown`, `no_face` or `failed`. Each accepted face carries its own name, confidence, tags and greeting name. Keep identity data out of public dashboards. Treat expired or stale results as unsuitable for time-sensitive actions.

The connection sensor checks authenticated API access. The last camera result and duration sensors summarize live camera events without storing names or photos in their attributes. Duration includes the wait between attempts. Profile tests stay within the app.

## Development

CI runs HACS validation, Hassfest and a disposable Home Assistant instance against a local test server. To run the Core test on a Docker host, see [the validation workflow](.github/workflows/validate.yaml).
