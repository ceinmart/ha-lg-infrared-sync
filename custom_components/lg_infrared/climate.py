# v1 • 2026-12-29 12:00 -03:00 • Codex (ChatGPT) • ha-lg-infrared-sync • Extend native LG AC memory without changing entity IDs.
from math import ceil

from homeassistant.components.lg_infrared import climate as core
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN

PARALLEL_UPDATES = 1


async def async_setup_entry(hass, entry, async_add_entities):
    if entry.data[core.CONF_DEVICE_TYPE] != core.LGDeviceType.AC:
        return
    emitter = entry.data[core.CONF_INFRARED_ENTITY_ID]
    receiver = entry.data.get(core.CONF_INFRARED_RECEIVER_ENTITY_ID)
    entity = (
        SyncReceiver(entry, emitter, receiver)
        if receiver
        else SyncClimate(entry, emitter)
    )
    async_add_entities([entity])


class SyncMixin:
    """Keep the native state machine, including physical remote and restore behavior."""

    _sync_pending = False
    _sending = 0
    _revision = 0
    _import_info = None

    @property
    def extra_state_attributes(self):
        attrs = dict(super().extra_state_attributes or {})
        if self._import_info:
            attrs["last_smartthinq_import"] = self._import_info
        return attrs

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        state = await self.async_get_last_state()
        if state is None or state.state in (STATE_UNKNOWN, STATE_UNAVAILABLE):
            return
        # Core rounds on restore. Preserve the original setpoint until a frame needs it.
        data = await self.async_get_last_climate_data(validate_range=True)
        if data and data.native_target_temperature is not None:
            self._attr_native_target_temperature = float(data.native_target_temperature)
        self._import_info = state.attributes.get("last_smartthinq_import")

    def apply_import(self, fields, info):
        """Apply validated values synchronously. Never call a setter or the emitter."""
        self._set_hvac_mode_state(core.HVACMode(fields["hvac_mode"]))
        if "temperature" in fields:
            self._attr_native_target_temperature = fields["temperature"]
        if "fan_mode" in fields:
            self._attr_fan_mode = fields["fan_mode"]
        if "swing_mode" in fields:
            self._attr_swing_mode = fields["swing_mode"]
        if "swing_horizontal_mode" in fields:
            self._attr_swing_horizontal_mode = fields["swing_horizontal_mode"]
        self._import_info = info
        self._revision += 1
        self.async_write_ha_state()

    async def _send_command(self, command):
        self._sending += 1
        self._revision += 1
        try:
            await super()._send_command(command)
        finally:
            self._sending -= 1

    async def async_set_temperature(self, **kwargs):
        self._revision += 1
        kwargs["temperature"] = ceil(kwargs["temperature"])
        await super().async_set_temperature(**kwargs)

    async def async_set_hvac_mode(self, hvac_mode):
        mode = core._HA_MODE_TO_LIB[hvac_mode]
        temp = ceil(self._attr_native_target_temperature or core.MIN_TEMP)
        await self._send_command(self._build_command(mode, temp, self._attr_fan_mode))
        if mode in core._TEMPERATURE_MODES:
            self._attr_native_target_temperature = float(temp)
        self._set_hvac_mode_state(hvac_mode)
        self.async_write_ha_state()

    async def async_set_fan_mode(self, fan_mode):
        self._revision += 1
        mode = core._HA_MODE_TO_LIB[self._attr_hvac_mode]
        if mode is not core.LgAcMode.OFF:
            temp = ceil(self._attr_native_target_temperature or core.MIN_TEMP)
            await self._send_command(self._build_command(mode, temp, fan_mode))
            if mode in core._TEMPERATURE_MODES:
                self._attr_native_target_temperature = float(temp)
        self._attr_fan_mode = fan_mode
        self.async_write_ha_state()


class SyncClimate(SyncMixin, core.LgAcClimateEntity):
    """Emitter-only device."""


class SyncReceiver(SyncMixin, core.LgAcClimateWithReceiver):
    """Device with emitter and physical remote receiver."""

    def _handle_signal(self, signal):
        self._revision += 1
        super()._handle_signal(signal)
