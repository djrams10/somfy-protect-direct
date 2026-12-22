from homeassistant.components.sensor import SensorEntity, SensorDeviceClass, SensorStateClass
from homeassistant.helpers.update_coordinator import CoordinatorEntity


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([Battery(entry.runtime_data)])


class Battery(CoordinatorEntity, SensorEntity):
    _attr_name = "Somfy Protect Direct Beta batterie minimale"
    _attr_device_class = SensorDeviceClass.BATTERY
    _attr_native_unit_of_measurement = "%"
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator):
        super().__init__(coordinator)
        self._attr_unique_id = coordinator.site_id + "_battery"

    @property
    def native_value(self):
        return self.coordinator.data.get("battery")