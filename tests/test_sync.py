# v2 • 2026-12-29 13:15 -03:00 • Original: 2026-12-29 12:00 -03:00 • Codex (ChatGPT) • ha-lg-infrared-sync • Offline tests against Home Assistant Core.
import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock, patch

from homeassistant.exceptions import ServiceValidationError
from homeassistant.util import dt

from custom_components import lg_infrared as pkg
from custom_components.lg_infrared import climate, sync

core = climate.core
IR = "climate.test_ir"
AC = "climate.test_cloud"


def report(**attrs):
    return NS(
        state="cool",
        last_reported=dt.utcnow(),
        attributes={
            "temperature": 23.5,
            "temperature_unit": "°C",
            "fan_mode": "LOW_MID",
            "swing_mode": "MiddleTop2",
            "swing_horizontal_mode": "Center",
            **attrs,
        },
    )


class TestImport(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        entry = NS(
            entry_id="test",
            data={
                core.CONF_DEVICE_TYPE: core.LGDeviceType.AC,
                core.CONF_INFRARED_ENTITY_ID: "infrared.fake",
            },
        )
        added = []
        await climate.async_setup_entry(None, entry, added.extend)
        self.ir = added[0]
        self.ir.async_write_ha_state = Mock()
        self.emitter = self.enterContext(
            patch.object(
                core.InfraredEmitterConsumerEntity,
                "_send_command",
                new_callable=AsyncMock,
            )
        )
        self.coord = NS(data=object(), last_update_success=True)
        self.source = NS(available=True, coordinator=self.coord)
        entities = {IR: self.ir, AC: self.source}
        self.hass = NS(
            data={sync.DATA_INSTANCES: {"climate": NS(get_entity=entities.get)}},
            states=NS(get=lambda _: self.snapshot),
            services=Mock(),
        )
        self.rows = {
            k: NS(
                entity_id=k,
                platform=p,
                area_id="room",
                device_id=None,
                domain="climate",
                disabled_by=None,
            )
            for k, p in [(IR, sync.TARGET), (AC, sync.SOURCE)]
        }
        self.enterContext(
            patch.object(
                sync.er,
                "async_get",
                return_value=NS(async_get=self.rows.get, entities=self.rows),
            )
        )
        self.enterContext(patch.object(sync.dr, "async_get", return_value=Mock()))
        self.call = NS(
            context=NS(user_id=None),
            data={"entity_id": [IR], "source_entity": AC},
            return_response=True,
        )
        self.source.async_update_ha_state = self.refresh
        await pkg.async_setup(self.hass, {})
        args = self.hass.services.async_register.call_args
        self.action = args.args[2]
        self.call.data = args.kwargs["schema"]({"entity_id": IR, "source_entity": AC})

    async def refresh(self, force):
        self.assertTrue(force)
        self.coord.data = NS(is_on=True, operation="ON")
        self.snapshot = report()

    async def test_import_and_next_frame(self):
        result = await self.action(self.call)
        self.emitter.assert_not_called()
        self.assertEqual(result["preserved"], [])
        self.assertEqual(self.ir.native_target_temperature, 23.5)
        self.assertEqual(self.ir.fan_mode, "medium_low")
        self.assertEqual(self.ir.swing_mode, "middle_high")
        self.assertEqual(self.ir.swing_horizontal_mode, "middle")
        self.assertEqual(self.ir.hvac_mode, "cool")
        await self.ir.async_set_fan_mode("high")
        cmd = self.emitter.call_args.args[0]
        self.assertEqual(cmd.temperature, 24)
        self.assertEqual(cmd.mode, core.LgAcMode.COOL)
        self.assertEqual(self.ir.native_target_temperature, 24)
        self.assertEqual(
            self.ir.extra_state_attributes["last_smartthinq_import"]["imported"][
                "temperature"
            ],
            23.5,
        )

    async def test_partial(self):
        await self.action(self.call)

        async def partial(force):
            await self.refresh(force)
            self.snapshot = report(
                temperature=99,
                fan_mode="diffuse",
                swing_mode=None,
                swing_horizontal_mode="RightHalf",
            )

        self.source.async_update_ha_state = partial
        result = await self.action(self.call)
        self.assertEqual(result["preserved"], ["temperature", "fan_mode", "swing_mode"])
        self.assertEqual(self.ir.native_target_temperature, 23.5)
        self.assertEqual(self.ir.swing_horizontal_mode, "right_half")
        self.emitter.assert_not_called()

    async def test_stale_or_reset_or_changed(self):
        for failure in (
            "cache",
            "reset",
            "timeout",
            "late",
            "changed",
            "failed",
            "unsupported",
        ):

            async def bad(force):
                old = self.coord.data
                await self.refresh(force)
                self.coord.last_update_success = failure != "failed"
                if failure == "cache":
                    self.coord.data = old
                if failure == "reset":
                    self.coord.data = NS(is_on=False, operation=None)
                    self.snapshot.state = "off"
                if failure == "timeout":
                    raise TimeoutError
                if failure == "late":
                    self.snapshot.last_reported = dt.utcnow().replace(year=2000)
                if failure == "changed":
                    self.ir._revision += 1
                if failure == "unsupported":
                    self.snapshot.state = "heat_cool"

            self.source.async_update_ha_state = bad
            with (
                self.subTest(failure=failure),
                self.assertRaises(ServiceValidationError),
            ):
                await self.action(self.call)
            self.assertFalse(self.ir._sync_pending)
        self.ir.async_write_ha_state.assert_not_called()
        self.emitter.assert_not_called()

    async def test_wrong_room_and_busy(self):
        self.source.async_update_ha_state = AsyncMock()
        self.rows[AC].area_id = "other"
        with self.assertRaises(ServiceValidationError):
            await self.action(self.call)
        self.rows[AC].area_id = "room"
        self.ir._sync_pending = True
        with self.assertRaises(ServiceValidationError):
            await self.action(self.call)
        self.source.async_update_ha_state.assert_not_called()
        self.emitter.assert_not_called()

    async def test_off_and_swing(self):
        await self.action(self.call)

        async def off(force):
            await self.refresh(force)
            self.snapshot.state = "off"
            self.coord.data = NS(is_on=False, operation="OFF")

        self.source.async_update_ha_state = off
        await self.action(self.call)
        self.emitter.assert_not_called()
        self.assertEqual(self.ir.hvac_mode, "off")
        await self.ir.async_set_swing_mode("highest")
        self.assertEqual(self.ir.native_target_temperature, 23.5)
        await self.ir.async_turn_on()
        self.assertEqual(self.ir.hvac_mode, "cool")
        self.assertEqual(self.emitter.call_args.args[0].temperature, 24)

    async def test_actual_service_registry(self):
        from homeassistant.core import HomeAssistant

        hass = HomeAssistant("/nonexistent-lg-sync-test")
        hass.data[sync.DATA_INSTANCES] = self.hass.data[sync.DATA_INSTANCES]
        self.ir.hass = hass
        self.ir.entity_id = IR
        self.ir.platform = Mock(platform_name="lg_infrared", platform_translations={})
        self.ir._platform_state = type(self.ir._platform_state).ADDED
        del self.ir.async_write_ha_state
        await pkg.async_setup(hass, {})

        async def fresh(force):
            await self.refresh(force)
            hass.states.async_set(AC, "cool", self.snapshot.attributes)

        self.source.async_update_ha_state = fresh
        result = await hass.services.async_call(
            "lg_infrared",
            "sync_state",
            {"entity_id": IR, "source_entity": AC},
            blocking=True,
            return_response=True,
        )
        self.assertEqual(result["imported"]["temperature"], 23.5)
        self.assertEqual(hass.states.get(IR).state, "cool")
        self.assertEqual(hass.states.get(IR).attributes["temperature"], 23.5)
        self.assertEqual(hass.states.get(IR).attributes["swing_mode"], "middle_high")
        self.emitter.assert_not_called()

    async def test_restore_receiver(self):
        await self.action(self.call)
        extra = self.ir.extra_restore_state_data
        entry = NS(
            entry_id="test2",
            data={
                core.CONF_DEVICE_TYPE: core.LGDeviceType.AC,
                core.CONF_INFRARED_ENTITY_ID: "infrared.emitter",
                core.CONF_INFRARED_RECEIVER_ENTITY_ID: "infrared.receiver",
            },
        )
        added = []
        await climate.async_setup_entry(None, entry, added.extend)
        receiver = added[0]
        self.assertIsInstance(receiver, core.LgAcClimateWithReceiver)
        self.assertEqual(receiver.unique_id, "test2_climate")
        receiver.async_get_last_extra_data = AsyncMock(return_value=extra)
        receiver.async_get_last_state = AsyncMock(
            return_value=NS(
                state="cool",
                attributes={**self.ir.extra_state_attributes, "fan_mode": "low"},
            )
        )
        with patch.object(
            core.InfraredEmitterConsumerEntity, "async_added_to_hass", AsyncMock()
        ):
            await receiver.async_added_to_hass()
        self.assertEqual(receiver.native_target_temperature, 23.5)
        self.assertEqual(receiver.fan_mode, "low")
        self.assertEqual(
            receiver.extra_state_attributes, self.ir.extra_state_attributes
        )
        self.emitter.assert_not_called()

    async def test_offline_and_unauthorized(self):
        self.source.async_update_ha_state = AsyncMock()
        self.ir._attr_available = False
        with self.assertRaises(ServiceValidationError):
            await self.action(self.call)
        self.ir._attr_available = True
        self.call.context.user_id = "test"
        self.hass.auth = NS(
            async_get_user=AsyncMock(
                return_value=NS(permissions=NS(check_entity=lambda k, _: k == IR))
            )
        )
        with self.assertRaises(ServiceValidationError):
            await self.action(self.call)
        self.source.async_update_ha_state.assert_not_called()
        self.emitter.assert_not_called()

    async def test_official_is_local_and_partial(self):
        from homeassistant.core import State

        official = "climate.test_official"
        self.rows[official] = NS(
            platform="lg_thinq",
            domain="climate",
            area_id=None,
            device_id=None,
            disabled_by=None,
            entity_id=official,
        )
        self.source.async_update_ha_state = AsyncMock()
        self.snapshot = State(
            official,
            "cool",
            {
                "swing_mode": "on",
                "swing_horizontal_mode": "off",
                "fan_mode": "mid_high",
            },
        )
        self.call.data["official_entity"] = official
        result = await self.action(self.call)
        self.assertTrue(result["official"])
        self.assertEqual(self.ir.swing_mode, "swing")
        self.assertEqual(self.ir.fan_mode, "medium_high")
        self.assertEqual(result["preserved"], ["temperature", "swing_horizontal_mode"])
        self.rows[official].area_id = "other"
        with self.assertRaises(ServiceValidationError):
            await self.action(self.call)
        self.source.async_update_ha_state.assert_not_called()
        self.emitter.assert_not_called()

    async def test_all_positions(self):
        for pos, expected in zip(
            [
                "Top",
                "MiddleTop1",
                "MiddleTop2",
                "MiddleBottom2",
                "MiddleBottom1",
                "Bottom",
            ],
            ["highest", "high", "middle_high", "middle_low", "low", "lowest"],
            strict=True,
        ):
            self.assertEqual(
                sync.normalize(report(swing_mode=pos), self.ir)["swing_mode"], expected
            )
        for pos, expected in zip(
            [
                "Left",
                "MiddleLeft",
                "Center",
                "MiddleRight",
                "Right",
                "LeftHalf",
                "RightHalf",
                "Swing",
                "Off",
            ],
            [
                "left",
                "middle_left",
                "middle",
                "middle_right",
                "right",
                "left_half",
                "right_half",
                "swing",
                "off",
            ],
            strict=True,
        ):
            self.assertEqual(
                sync.normalize(report(swing_horizontal_mode=pos), self.ir)[
                    "swing_horizontal_mode"
                ],
                expected,
            )
        self.emitter.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
