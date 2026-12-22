from homeassistant.components.binary_sensor import BinarySensorEntity, BinarySensorDeviceClass
from homeassistant.helpers.update_coordinator import CoordinatorEntity


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([Status(entry.runtime_data, *args) for args in (
        ("fault", "défaut", BinarySensorDeviceClass.PROBLEM),
        ("low", "batterie faible", BinarySensorDeviceClass.BATTERY),
        ("mains", "secteur", BinarySensorDeviceClass.POWER),
        ("realtime", "temps réel", BinarySensorDeviceClass.CONNECTIVITY),
    )])


class Status(CoordinatorEntity, BinarySensorEntity):
    def __init__(self, coordinator, key, label, device_class):
        super().__init__(coordinator)
        self.key = key
        self._attr_name = f"Somfy Protect Direct Beta {label}"
        self._attr_unique_id = coordinator.site_id + "_" + key
        self._attr_device_class = device_class

    @property
    def is_on(self):
        return self.coordinator.data.get(self.key)

    @property
    def extra_state_attributes(self):
        if self.key == "fault":
            return {"faults": self.coordinator.data.get("faults", [])}
        return None