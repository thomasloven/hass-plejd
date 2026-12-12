"""Plejd entity helpers."""

from homeassistant.core import callback, HomeAssistant
from homeassistant.helpers.entity import Entity
from homeassistant.helpers import device_registry as dr
from homeassistant.const import EntityCategory

from .const import DOMAIN, MANUFACTURER
from .plejd_site import dt


def device_info(hass: HomeAssistant, device: dt.PlejdDevice, config_entry_id: str):
    info = {
        "identifiers": {(DOMAIN, device.device_identifier)},
        "name": device.name,
        "manufacturer": MANUFACTURER,
        "model": device.hardware,
        "suggested_area": device.room,
        "sw_version": str(device.firmware),
    }
    if not device.parent_identifier == device.device_identifier:
        parent = dr.async_get(hass).async_get_device_by_identifier(
            (DOMAIN, device.parent_identifier),
            config_entry_id,
        )

        if parent is not None:
            info["via_device_id"] = parent.id
    else:
        # A Plejd device can have several outputs, and every output is a separate
        # Device record in the cloud that shares the physical BLE address.
        # pyplejd makes whichever of those records is listed first the parent, so
        # if the cloud reorders them a different record claims the BLE connection
        # than the one already registered for this config entry. Device
        # registration then raises DeviceInfoError and the whole integration ends
        # up in setup_error. Only claim the connection if no sibling owns it yet,
        # and hang the duplicate under the sibling that does.
        owner = dr.async_get(hass).async_get_device_by_connection(
            (dr.CONNECTION_BLUETOOTH, device.ble_mac), config_entry_id
        )
        if owner is None or (DOMAIN, device.device_identifier) in owner.identifiers:
            info["connections"] = {(dr.CONNECTION_BLUETOOTH, device.ble_mac)}
        else:
            info["via_device_id"] = owner.id

    return info


class PlejdDeviceBaseEntity(Entity):
    """Representation of a Plejd device."""

    _attr_has_entity_name = True
    _attr_name = None

    def __init__(self, device: dt.PlejdDevice):
        """Set up entity."""
        super().__init__()
        self.device = device
        self.listener = None
        self._data = {}

    @property
    def device_info(self):
        """Return a device description for device registry."""
        return device_info(self.hass, self.device, self.platform.config_entry.entry_id)

    @property
    def unique_id(self):
        """Return unique identifier for the entity."""
        return ":".join(self.device.identifier)

    @property
    def entity_registry_visible_default(self):
        """Return if the device should be visible by default"""
        return not self.device.hidden

    @property
    def available(self) -> bool:
        """Returns whether the switch is avaiable."""
        return self._data.get("available", False)

    @callback
    def _handle_update(self, data) -> None:
        """When device state is updated from Plejd"""
        pass

    async def async_added_to_hass(self) -> None:
        """When entity is added to hass."""

        def _listener(data):
            self._data = data
            self._handle_update(data)
            self.async_write_ha_state()

        self.listener = self.device.subscribe(_listener)

    async def async_will_remove_from_hass(self) -> None:
        """When entity will be removed from hass."""
        if self.listener:
            self.listener()
        return await super().async_will_remove_from_hass()


class PlejdDeviceDiagnosticEntity(PlejdDeviceBaseEntity):
    """Base class for a diagnostic entity"""

    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_has_entity_name = False
    _id_suffix = "diagnostic"

    @property
    def unique_id(self):
        """Return unique identifier for the entity."""
        return ":".join(self.device.identifier) + self._id_suffix

    @property
    def available(self):
        return True

    @callback
    def _handle_update(self) -> None:
        """When device state is updated from Plejd"""
        pass

    async def async_added_to_hass(self) -> None:
        """When entity is added to hass."""

        def _listener():
            self._handle_update()
            self.async_write_ha_state()

        self.listener = self.device.hw.subscribe(_listener)


@callback
def register_unknown_device(
    hass: HomeAssistant, device: dt.PlejdDevice, config_entry_id: str
):
    """Add a empty device to the device registry for unknown devices."""
    device_registry = dr.async_get(hass)
    device_registry.async_get_or_create(
        config_entry_id=config_entry_id,
        **device_info(hass, device, config_entry_id),
    )
