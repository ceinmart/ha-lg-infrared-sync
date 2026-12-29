# v2 • 2026-12-29 13:15 -03:00 • Original: 2026-12-29 12:00 -03:00 • Codex (ChatGPT) • ha-lg-infrared-sync • Manual SmartThinQ read, validation and state import.
import asyncio
from math import isfinite

from homeassistant.auth.permissions.const import POLICY_CONTROL
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.entity_component import DATA_INSTANCES
from homeassistant.util import dt

from .climate import SyncMixin

SOURCE = "smartthinq_sensors"
TARGET = "lg_infrared"
FANS = {
    "auto": "auto",
    "low": "low",
    "low_mid": "medium_low",
    "medium": "medium",
    "mid_high": "medium_high",
    "high": "high",
    "quiet": "quiet",
}
VERTICAL = {
    "off": "off",
    "top": "highest",
    "middletop1": "high",
    "middletop2": "middle_high",
    "middlebottom2": "middle_low",
    "middlebottom1": "low",
    "bottom": "lowest",
    "swing": "swing",
}
HORIZONTAL = {
    "off": "off",
    "left": "left",
    "middleleft": "middle_left",
    "center": "middle",
    "middleright": "middle_right",
    "right": "right",
    "lefthalf": "left_half",
    "righthalf": "right_half",
    "swing": "swing",
}


def require(ok, message):
    if not ok:
        raise ServiceValidationError(message)


def normalize(state, target):
    """Reject ambiguous operating modes. Keep missing or incompatible settings intact."""
    require(
        state and state.state in target.hvac_modes,
        "Modo ausente ou incompatível com LG IR.",
    )
    values = {"hvac_mode": state.state}
    attrs = state.attributes
    temp = attrs.get("temperature")
    if (
        type(temp) in (int, float)
        and isfinite(temp)
        and attrs.get("temperature_unit") == "°C"
        and target.min_temp <= temp <= target.max_temp
    ):
        values["temperature"] = float(temp)
    for key, mapping, allowed in (
        ("fan_mode", FANS, target.fan_modes),
        ("swing_mode", VERTICAL, target.swing_modes),
        ("swing_horizontal_mode", HORIZONTAL, target.swing_horizontal_modes),
    ):
        value = mapping.get(str(attrs.get(key)).lower())
        if value is not None and value in allowed:
            values[key] = value
    return values


def validate_pair(hass, target_id, source_id):
    registry = er.async_get(hass)
    devices = dr.async_get(hass)

    def area(row):
        device = devices.async_get(row.device_id) if row.device_id else None
        return row.area_id or (device and device.area_id)

    target = registry.async_get(target_id)
    source = registry.async_get(source_id)
    require(
        target
        and source
        and target.platform == TARGET
        and source.platform == SOURCE
        and target.domain == source.domain == "climate",
        "Par de integrações inválido.",
    )
    room = area(target)
    require(room and room == area(source), "Os aparelhos precisam estar na mesma área.")
    candidates = {
        row.entity_id
        for row in registry.entities.values()
        if row.domain == "climate"
        and row.platform in (TARGET, SOURCE)
        and not row.disabled_by
        and area(row) == room
    }
    require(
        candidates == {target_id, source_id}, "Há mais de um par possível nesta área."
    )


def import_official(hass, target_id, target, official_id):
    """Read the explicitly selected local HA state. No refresh or IR action."""
    registry = er.async_get(hass)
    row = registry.async_get(official_id)
    require(
        row
        and row.domain == "climate"
        and row.platform == "lg_thinq"
        and not row.disabled_by,
        "Fonte oficial inválida.",
    )

    def area(item):
        dev = dr.async_get(hass).async_get(item.device_id) if item.device_id else None
        return item.area_id or (dev and dev.area_id)

    room = area(row)
    require(
        not room or room == area(registry.async_get(target_id)),
        "A fonte oficial está em outra área.",
    )
    state = hass.states.get(official_id)
    fields = normalize(state, target)
    for key in ("swing_mode", "swing_horizontal_mode"):
        if state.attributes.get(key) == "on":
            fields[key] = "swing"
        elif state.attributes.get(key) == "off":
            # A stopped vane may be at any fixed position.
            fields.pop(key, None)
    info = {
        "source": official_id,
        "timestamp": dt.utcnow().isoformat(),
        "source_reported": state.last_reported.isoformat(),
        "official": True,
        "imported": fields,
        "preserved": [
            key
            for key in (
                "hvac_mode",
                "temperature",
                "fan_mode",
                "swing_mode",
                "swing_horizontal_mode",
            )
            if key not in fields
        ],
    }
    target.apply_import(fields, info)
    return info


async def sync_state(hass, call):
    targets = call.data["entity_id"]
    require(len(targets) == 1, "Selecione apenas um ar LG IR.")
    target_id, source_id = targets[0], call.data["source_entity"]
    official = call.data.get("official_entity")
    if uid := call.context.user_id:
        user = await hass.auth.async_get_user(uid)
        require(
            user
            and all(
                user.permissions.check_entity(k, POLICY_CONTROL)
                for k in (source_id, target_id, official)
                if k
            ),
            "Sem acesso aos dois aparelhos.",
        )
    validate_pair(hass, target_id, source_id)
    component = hass.data[DATA_INSTANCES]["climate"]
    target = component.get_entity(target_id)
    source = component.get_entity(source_id)
    require(
        isinstance(target, SyncMixin) and target.available, "Emissor IR indisponível."
    )
    require(not target._sync_pending and not target._sending, "Aparelho ocupado.")
    if official:
        return import_official(hass, target_id, target, official)
    require(
        source and source.available and hasattr(source, "coordinator"),
        "SmartThinQ indisponível.",
    )
    require(not getattr(source, "_use_h_mode", False), "Eixo de oscilação ambíguo.")
    target._sync_pending = True
    try:
        revision = target._revision
        coordinator = source.coordinator
        previous = coordinator.data
        started = dt.utcnow()
        # SmartThinQ 0.43.0 keeps the old status object on some errors.
        # A successful action or a new HA timestamp alone cannot prove freshness.
        async with asyncio.timeout(35):
            await source.async_update_ha_state(True)
        require(
            component.get_entity(target_id) is target
            and component.get_entity(source_id) is source,
            "A integração recarregou. Tente novamente.",
        )
        validate_pair(hass, target_id, source_id)
        require(
            target.available and target._revision == revision and not target._sending,
            "O controle IR mudou durante a leitura.",
        )
        state = hass.states.get(source_id)
        fresh = coordinator.data
        require(
            source.available
            and coordinator.last_update_success
            and fresh is not None
            and fresh is not previous
            and getattr(fresh, "operation", None) is not None
            and state
            and state.last_reported >= started
            and getattr(fresh, "is_on", None) == (state.state != "off"),
            "A SmartThinQ não confirmou uma nova leitura.",
        )
        fields = normalize(state, target)
        keys = (
            "hvac_mode",
            "temperature",
            "fan_mode",
            "swing_mode",
            "swing_horizontal_mode",
        )
        info = {
            "source": source_id,
            "timestamp": state.last_reported.isoformat(),
            "imported": fields,
            "preserved": [key for key in keys if key not in fields],
        }
        target.apply_import(fields, info)
        return info
    except TimeoutError as err:
        raise ServiceValidationError(
            "Tempo de leitura da SmartThinQ esgotado."
        ) from err
    finally:
        target._sync_pending = False
