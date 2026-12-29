# v2 • 2026-12-29 13:15 -03:00 • Original: 2026-12-29 12:00 -03:00 • Codex (ChatGPT) • ha-lg-infrared-sync • Register a single-appliance import action.
import probatio

from homeassistant.components.lg_infrared import (
    async_migrate_entry as async_migrate_entry,
    async_setup_entry as async_setup_entry,
    async_unload_entry as async_unload_entry,
)
from homeassistant.core import SupportsResponse
from homeassistant.helpers import config_validation as cv


from .sync import sync_state


async def async_setup(hass, config):

    async def handle(call):
        result = await sync_state(hass, call)
        return result if call.return_response else None

    hass.services.async_register(
        "lg_infrared",
        "sync_state",
        handle,
        schema=probatio.Schema(
            {
                probatio.Required("entity_id"): cv.entity_ids,
                probatio.Required("source_entity"): cv.entity_id,
                probatio.Optional("official_entity"): cv.entity_id,
            }
        ),
        supports_response=SupportsResponse.OPTIONAL,
    )
    return True
