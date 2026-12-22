"""Somfy Protect Direct entry lifecycle."""
import asyncio
import json
import logging
import time
from datetime import timedelta
from pathlib import Path

import aiohttp
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .core import AlarmState, Client, EVENTS, SomfyError, health, session

DOMAIN = "somfy_protect_direct_beta"
PLATFORMS = ["alarm_control_panel", "sensor", "binary_sensor"]
_LOGGER = logging.getLogger(__name__)


def cache_path(hass, site_id):
    import hashlib
    key = hashlib.sha256(site_id.encode()).hexdigest()
    return Path(hass.config.path(f"somfy_protect_beta_{key}.json"))


class Coordinator(DataUpdateCoordinator):
    def __init__(self, hass, entry, client):
        super().__init__(hass, _LOGGER, name=DOMAIN, config_entry=entry,
                         update_interval=timedelta(seconds=30))
        self.entry = entry
        self.client = client
        self.site_id = entry.data["site_id"]
        self.alarm = AlarmState()
        self.health = {}
        self.last_health = 0
        self.realtime = False
        self.task = None
        self.expiry_task = None
        self.command_lock = asyncio.Lock()

    def snapshot(self):
        return dict(self.health, alarm=self.alarm.state(), realtime=self.realtime)

    async def _async_update_data(self):
        try:
            revision = self.alarm.revision
            result = await self.client.site(self.site_id)
            self.alarm.poll(result["security_level"], revision)
        except (SomfyError, OSError, ValueError, KeyError) as err:
            raise UpdateFailed("Somfy state unavailable") from None
        if time.monotonic() - self.last_health >= 300 or not self.health:
            self.last_health = time.monotonic()
            try:
                self.health = health(await self.client.devices(self.site_id))
            except (SomfyError, OSError, ValueError, KeyError):
                self.health = {}
        return self.snapshot()

    def publish(self):
        if self.last_update_success:
            self.async_set_updated_data(self.snapshot())

    async def expire_alarm(self):
        until = self.alarm.trigger_until
        if until:
            await asyncio.sleep(max(0, until - time.time()))
            self.publish()

    async def listen(self):
        delay = 5
        while True:
            try:
                token = await self.client.authenticate()
                async with self.client.http.ws_connect(
                    EVENTS, params={"token": token}, heartbeat=20,
                    max_msg_size=262144,
                ) as ws:
                    while True:
                        msg = await asyncio.wait_for(ws.receive(), timeout=1800)
                        if msg.type != aiohttp.WSMsgType.TEXT:
                            if msg.type in (aiohttp.WSMsgType.CLOSE, aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.ERROR):
                                break
                            continue
                        try:
                            event = json.loads(msg.data)
                        except ValueError:
                            continue
                        if not isinstance(event, dict):
                            continue
                        key = event.get("key")
                        if key == "websocket.connection.ready":
                            self.realtime = True
                            delay = 5
                            self.publish()
                            continue
                        if key == "websocket.error.token":
                            if self.client.token and self.client.token["access_token"] == token:
                                self.client.token["expires_at"] = 0
                            break
                        if isinstance(event.get("message_id"), str):
                            await ws.send_json({"ack": True, "message_id": event["message_id"], "client": "Android"})
                        if event.get("site_id") != self.site_id:
                            continue
                        if key in ("device.status", "device.offline"):
                            self.last_health = 0
                            continue
                        self.alarm.event(event)
                        self.publish()
                        if self.expiry_task:
                            self.expiry_task.cancel()
                        self.expiry_task = asyncio.create_task(self.expire_alarm())
            except (SomfyError, OSError, ValueError, KeyError, TimeoutError, aiohttp.ClientError):
                pass
            finally:
                self.realtime = False
                self.publish()
            await asyncio.sleep(max(delay, self.client.blocked - time.time()))
            delay = min(delay * 2, 300)

    async def close(self):
        tasks = [t for t in (self.task, self.expiry_task) if t]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await self.client.http.close()


async def async_setup_entry(hass, entry):
    client = Client(session(), cache_path(hass, entry.data['site_id']))
    coordinator = Coordinator(hass, entry, client)
    try:
        await coordinator.async_config_entry_first_refresh()
    except Exception:
        await coordinator.close()
        raise
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    coordinator.task = entry.async_create_background_task(hass, coordinator.listen(), "Somfy Protect events")
    return True


async def async_unload_entry(hass, entry):
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    await entry.runtime_data.close()
    return True