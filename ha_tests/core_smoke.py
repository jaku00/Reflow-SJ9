"""Boot real Home Assistant in isolated CI. All devices and station bytes are mock."""
import asyncio
from pathlib import Path
import shutil
import tempfile
from unittest.mock import patch

from homeassistant import bootstrap, runner
from homeassistant.const import __version__
from homeassistant.exceptions import HomeAssistantError

from musicflow.server.__main__ import FixedSpeakerManager
from musicflow.server.http import HttpServer
from musicflow.server import favorites, relay
from tests.fake_speaker import FakeSpeaker

DOMAIN = "reflow_sj9"


async def check(hass, server, speaker):
    data = {"host": "127.0.0.1", "port": server.port}
    flow = hass.config_entries.flow
    result = await flow.async_init(DOMAIN, context={"source": "user"}, data=data)
    assert result["type"] == "create_entry", result.get("errors", result["type"])
    entry = result["result"]
    await hass.async_block_till_done()
    assert entry.state.value == "loaded", entry.state
    c = entry.runtime_data
    result = await flow.async_init(DOMAIN, context={"source": "user"}, data=data)
    assert result.get("reason") == "already_configured", result
    result = await flow.async_init(DOMAIN, context={"source": "user"}, data=dict(data, host="8.8.8.8"))
    assert result["errors"]["host"] == "invalid_host"
    from homeassistant.helpers import entity_registry as er
    registry = er.async_get(hass)
    entities = {e.unique_id.removeprefix(entry.entry_id + "_"): e.entity_id
                for e in er.async_entries_for_config_entry(registry, entry.entry_id)}
    print("Entities", entities)
    assert len(entities) == 10
    state = lambda key: hass.states.get(entities[key])
    assert state("online").state == "on"
    assert state("station").state == "unavailable"
    assert state("version").state.startswith("1.")
    async def call(key, service, **args):
        entity = entities[key]
        await hass.services.async_call(entity.split(".")[0], service, {"entity_id": entity, **args}, blocking=True)

    await call("player", "volume_set", volume_level=0.19)
    assert c.data["speaker"]["volume"] == 19
    await call("player", "volume_mute", is_volume_muted=True)
    await call("functions", "select_option", option="Bluetooth")
    await call("eq_presets", "select_option", option="Bass")
    await call("bass", "set_value", value=1)
    assert speaker.state["function"] == 1 and speaker.state["mute"]
    assert speaker.state["eq"]["bass"] == 7 and speaker.state["eq"]["currenteq"] == 1

    def change(action, row):
        return favorites.update(server.favorites_path, action, row)
    item = {"name": "Test station", "url": "https://radio.example/test"}
    first, = await asyncio.to_thread(change, "add", item)
    await c.async_refresh()
    assert state("station").attributes["options"] == ["Test station"]
    changed, = await asyncio.to_thread(change, "edit", dict(first, name="Renamed"))
    try:
        await call("station", "select_option", option="Test station")
    except HomeAssistantError:
        pass
    else:
        raise AssertionError("Stale station was accepted")
    await c.async_refresh()
    async def synthetic(url, hosts):
        assert url == item["url"]
        yield relay.FORMATS["audio/mpeg"], bytes(32768)
        await asyncio.Event().wait()
    with patch.object(relay, "source", synthetic):
        await call("station", "select_option", option="Renamed")
        assert state("station").state == "Renamed"
        assert "radio.example" not in str(state("station").attributes)
        await call("player", "media_stop")
        await call("player", "play_media", media_content_type="favorite", media_content_id="Renamed")
        await call("player", "media_stop")
    assert len([m for m in speaker.received if m["msg"] == "LOCAL_PLAY_URL"]) == 2
    # The mock speaker records the command and never opens this URL.
    origin = "http://10.0.0.8:8097"
    url = origin + "/flow/session/queue/item/media_player.reflow_sj9.mp3"

    async def play_music(value):
        await call("player", "play_media", media_content_type="music", media_content_id=value)

    for value in (url, origin.replace("8097", "8098") + "/single/a/b/c/d.mp3"):
        try:
            await play_music(value)
        except HomeAssistantError:
            pass
        else:
            raise AssertionError("Unexpected stream accepted")
        options = hass.config_entries.options
        result = await options.async_init(entry.entry_id, data={"music_assistant_origin": origin})
        assert result["type"] == "create_entry", result
    await play_music(url)
    assert c.last_station is None
    await call("player", "media_stop")
    messages = [m for m in speaker.received if m["msg"] == "LOCAL_PLAY_URL"]
    assert len(messages) == 3 and url in str(messages[-1])
    assert (await c.gateway.favorites())[changed["id"]] == changed
    await asyncio.to_thread(change, "delete", changed)
    await c.async_refresh()
    assert state("station").state == "unavailable"

    # Feed the actual entity consecutive snapshots without sending device commands.
    from homeassistant.core import callback
    from homeassistant.const import EVENT_STATE_CHANGED
    changes = []

    @callback
    def record(event):
        if event.data["entity_id"] == entities["player"]:
            new = event.data["new_state"]
            changes.append((new.state, new.attributes.get("media_title"),
                            new.attributes.get("media_content_id")))

    original = c.data
    def publish(path, title):
        info = dict(original["info"], now_playing=dict(path=path, station=title))
        player = dict(original["speaker"], play={"state": "playing"})
        c.async_set_updated_data(dict(original, info=info, speaker=player))

    publish("music_assistant", url)
    await hass.async_block_till_done()
    assert state("player").attributes["media_title"] == "Music Assistant"
    assert url not in str(state("player").attributes)
    unsubscribe = hass.bus.async_listen(EVENT_STATE_CHANGED, record)
    try:
        publish("relay", "News")
        publish("relay", "Talk")
        publish("music_assistant", url)
        await hass.async_block_till_done()
        assert changes == [
            ("idle", None, None),
            ("playing", "News", "reflow_sj9:radio"),
            ("playing", "Talk", "reflow_sj9:radio"),
            ("playing", "Music Assistant", None),
        ], changes
    finally:
        unsubscribe()
        c.async_set_updated_data(original)
    assert await hass.config_entries.async_unload(entry.entry_id)
    print("PASS UI setup, controls, shared favorites, relay, stale changes and unload")


async def main():
    print("Testing HA Core", __version__)
    with tempfile.TemporaryDirectory() as root:
        config = Path(root)
        shutil.copytree("custom_components", config / "custom_components")
        (config / "configuration.yaml").write_text("homeassistant:\n  name: Test\n  time_zone: UTC\n")
        hass = await bootstrap.async_setup_hass(runner.RuntimeConfig(config_dir=root, skip_pip=True))
        assert hass is not None
        await hass.async_start()
        speaker = await FakeSpeaker(tcp_port=19761, udp_port=19762).start()
        mgr = FixedSpeakerManager("127.0.0.1", 19761)
        server = await HttpServer(mgr, "127.0.0.1", 0).start()
        server.favorites_path = config / "test.sqlite3"
        server.relay_hosts = {"radio.example"}
        try:
            await mgr.start()
            while not next(iter(mgr.speakers.values())).state["online"]:
                await asyncio.sleep(.05)
            await check(hass, server, speaker)
        finally:
            await server.stop()
            await mgr.stop()
            await speaker.stop()
            await hass.async_stop(force=True)


with asyncio.Runner(loop_factory=runner.create_event_loop) as loop:
    loop.run(asyncio.wait_for(main(), 120))
