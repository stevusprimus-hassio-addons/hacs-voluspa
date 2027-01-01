"""Boot disposable Home Assistant with a loopback-only Voluspa test double."""

import asyncio
import tempfile
from pathlib import Path

from aiohttp import web
from homeassistant.bootstrap import async_setup_hass
from homeassistant.helpers.service import async_get_all_descriptions
from homeassistant.runner import RuntimeConfig
from probatio import Invalid

KEY = "test" * 8
EVENT = "a" * 32


async def run():
    config = Path(tempfile.mkdtemp())
    (config / "custom_components").symlink_to("/integration/custom_components")
    (config / "configuration.yaml").write_text(
        "homeassistant:\n  name: Test\n  time_zone: UTC\n  country: US\n"
        "  latitude: 0\n  longitude: 0\n  elevation: 0\n  unit_system: metric\n"
        "persistent_notification:\n"
    )
    hass = await async_setup_hass(RuntimeConfig(str(config), skip_pip=True))
    await hass.async_start()
    await hass.async_block_till_done()
    posts = []
    legacy = True

    async def api(request):
        if request.path == "/v1/capabilities" and legacy:
            return web.json_response({"detail": "Not Found"}, status=404)
        if request.headers.get("Authorization") != "Bearer " + KEY:
            return web.json_response({}, status=401)
        if request.path == "/v1/capabilities":
            return web.json_response(
                {
                    "app": "voluspa",
                    "api_version": 1,
                    "cameras": ["camera.front"],
                    "profiles": ["door"],
                }
            )
        if request.path == "/v1/events/" + EVENT:
            return web.json_response({"event_id": EVENT, "status": "completed"})
        if request.method == "GET":
            return web.json_response({"detail": "Unknown event"}, status=404)
        data = (
            await request.json()
            if request.path == "/v1/sessions"
            else dict(request.query)
        )
        posts.append((request.path, data))
        return web.json_response(
            {"event_id": EVENT, "request_id": data["request_id"]}, status=202
        )

    app = web.Application()
    app.router.add_route("*", "/v1/{path:.*}", api)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", 8787).start()
    try:
        flow = hass.config_entries.flow
        step = await flow.async_init("voluspa", context={"source": "user"})
        info = {"url": "http://127.0.0.1:8787", "api_key": KEY}
        bad = await flow.async_configure(step["flow_id"], {**info, "api_key": "w" * 32})
        assert bad["errors"]["api_key"] == "invalid_auth", bad
        invalid = await flow.async_configure(
            step["flow_id"], {**info, "url": info["url"] + "/untrusted/path"}
        )
        assert invalid["errors"]["url"] == "invalid_url"
        good = await flow.async_configure(step["flow_id"], info)
        assert good["type"] == "create_entry", good
        await hass.async_block_till_done()
        entry = good["result"]
        assert entry.state.value == "loaded", entry.state
        assert not posts
        assert hass.states.is_state("binary_sensor.voluspa_connection", "on")
        legacy = False
        await entry.runtime_data.async_refresh()
        schema = (await async_get_all_descriptions(hass))["voluspa"]["start_session"]
        assert schema["fields"]["profile"]["selector"]["select"]["options"] == [
            "door"
        ], schema

        async def call(name, **kwargs):
            return await hass.services.async_call(
                "voluspa", name, kwargs, blocking=True, return_response=True
            )

        session = await call("start_session", profile="door")
        assert posts[-1] == (
            "/v1/sessions",
            {"profile": "door", "request_id": session["request_id"]},
        )
        await call(
            "start_session",
            camera="camera.front",
            initial_delay=0,
            interval=2,
            max_attempts=10,
        )
        assert posts[-1][1]["initial_delay"] == 0
        await call("recognize", camera="camera.front", request_id="stable")
        assert posts[-1] == (
            "/v1/recognize",
            {"camera": "camera.front", "request_id": "stable"},
        )
        assert (await call("get_result", event_id=EVENT))["status"] == "completed"
        for data in (
            {},
            {"profile": "door", "interval": 1},
            {"camera": "camera.front", "profile": "door"},
            {"camera": "camera.front", "interval": 0},
        ):
            try:
                await call("start_session", **data)
            except Invalid:
                continue
            raise AssertionError(data)
        assert len(posts) == 3
        for index, (faces, expected) in enumerate(
            [
                ([], "no_face"),
                ([{"name": None}], "unknown"),
                ([{"name": "Example"}], "recognized"),
                ([], "failed"),
            ]
        ):
            hass.bus.async_fire(
                "voluspa_result",
                {
                    "source": "camera.front",
                    "created": index + 1,
                    "status": "failed" if expected == "failed" else "completed",
                    "faces": faces,
                    "elapsed_ms": 1234,
                },
            )
            await hass.async_block_till_done()
            assert hass.states.is_state("sensor.voluspa_last_camera_result", expected)
        assert hass.states.is_state("sensor.voluspa_last_camera_duration", "1234")
        another = await flow.async_init("voluspa", context={"source": "user"})
        assert another["reason"] in ("already_configured", "single_instance_allowed"), (
            another
        )
        change = await flow.async_init(
            "voluspa", context={"source": "reconfigure", "entry_id": entry.entry_id}
        )
        done = await flow.async_configure(change["flow_id"], info)
        assert done["reason"] == "reconfigure_successful"
        await hass.async_block_till_done()
        assert await hass.config_entries.async_unload(entry.entry_id)
        assert await hass.config_entries.async_setup(entry.entry_id)
        print(
            "PASS: setup, authentication, both API versions, suggestions, actions, results and reload"
        )
    finally:
        await runner.cleanup()
        await hass.async_stop()


asyncio.run(run())
