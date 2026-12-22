from homeassistant.components.alarm_control_panel import AlarmControlPanelEntity, AlarmControlPanelEntityFeature, AlarmControlPanelState
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from .core import SomfyError
from . import DOMAIN


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([Alarm(entry.runtime_data)])


class Alarm(CoordinatorEntity, AlarmControlPanelEntity):
    _attr_name = "Somfy Protect Direct Beta"
    _attr_code_arm_required = False
    _attr_should_poll = False

    def __init__(self, coordinator):
        super().__init__(coordinator)
        self._attr_unique_id = coordinator.site_id + "_alarm"

    @property
    def alarm_state(self):
        state = self.coordinator.data.get("alarm")
        return AlarmControlPanelState(state) if state else None

    @property
    def supported_features(self):
        if not self.coordinator.entry.options.get("allow_control", False):
            return AlarmControlPanelEntityFeature(0)
        return AlarmControlPanelEntityFeature.ARM_AWAY | AlarmControlPanelEntityFeature.ARM_NIGHT

    async def _command(self, level, code=None):
        c = self.coordinator
        if c.entry.options.get("allow_control", False) is not True:
            raise HomeAssistantError("Read-only test mode: command blocked")
        if not self.available:
            raise HomeAssistantError("Somfy unavailable: command blocked")
        async with c.command_lock:
            try:
                await c.client.set_level(c.site_id, level, allowed=c.entry.options.get("allow_control", False))
            except SomfyError:
                raise HomeAssistantError("Somfy command not confirmed; verify in Somfy app") from None
            await c.async_request_refresh()

    async def async_alarm_arm_away(self, code=None):
        await self._command("armed", code)

    async def async_alarm_arm_night(self, code=None):
        await self._command("partial", code)

    async def async_alarm_disarm(self, code=None):
        await self._command("disarmed", code)