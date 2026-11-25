import tempfile
import unittest
import yaml
from pathlib import Path
from unittest.mock import patch

from control.app import config


class ProductBoundaryTests(unittest.TestCase):
    def temp_config(self):
        temp = tempfile.TemporaryDirectory()
        paths = patch.multiple(
            config,
            DATA_DIR=temp.name,
            CONFIG_PATH=str(Path(temp.name) / "config.yaml"),
        )
        return temp, paths

    def test_lines_past_the_old_limit_can_be_saved_and_edited(self):
        temp, paths = self.temp_config()
        with temp, paths, patch.object(config, "_host_port_free", return_value=True):
            for iid in range(1, 65):
                config.upsert_instance({"id": str(iid), "name": f"SIM {iid}"})
            self.assertEqual(len(config.list_instances()), 64)
            self.assertTrue(config.line_allowed("64"))
            edited = config.upsert_instance({"id": "64", "name": "kept"})
            self.assertEqual(edited["name"], "kept")


    def test_remote_controls_are_preserved_on_load_save_and_render(self):
        temp, paths = self.temp_config()
        with temp, paths, patch.object(config, "_host_port_free", return_value=True):
            config.save({
                "settings": {"telegram": {"commands": {"enabled": True}}},
                "instances": {"1": {"id": "1", "sip": {
                    "external": [{"username": "remote", "password": "secret"}]}}},
            })
            loaded = config.load()
            self.assertEqual(loaded["settings"]["telegram"]["commands"], {"enabled": True})
            self.assertEqual(loaded["instances"]["1"]["sip"]["external"],
                             [{"username": "remote", "password": "secret"}])

            saved = config.upsert_instance({"id": "1", "sip": {
                "external": [{"username": "remote", "password": "secret"}]}})
            saved = config.upsert_instance({"id": "1", "sip": {"user_agent": "Custom"}})
            self.assertEqual(saved["sip"]["external"], [{"username": "remote", "password": "secret"}])
            with patch.object(config, "advertise_address", return_value=""), \
                    patch.object(config, "ice_advertise_address", return_value=""):
                rendered = config.render_instance_json(
                    {**saved, "imsi": "001010000000000", "mcc": "001", "mnc": "01"}, {})
            self.assertEqual(rendered["sip"]["external"], saved["sip"]["external"])

    def test_retired_activation_event_is_removed_from_every_notification_channel(self):
        temp, paths = self.temp_config()
        with temp, paths:
            config.save({
                "settings": {key: {"events": {"activation_reminder": True}}
                             for key in ("webhook", "telegram", "pushplus", "feishu")},
                "instances": {},
            })
            settings = config.load()["settings"]
            for key in ("webhook", "telegram", "pushplus", "feishu"):
                self.assertNotIn("activation_reminder", settings[key]["events"])
                self.assertTrue(settings[key]["events"]["software_update"])

    def test_legacy_feishu_settings_migrate_to_one_channel(self):
        temp, paths = self.temp_config()
        with temp, paths:
            with open(config.CONFIG_PATH, "w", encoding="utf-8") as handle:
                yaml.safe_dump({"settings": {"feishu": {
                    "enabled": True,
                    "url": "https://open.feishu.cn/open-apis/bot/v2/hook/test-token",
                    "secret": "secret",
                }}, "instances": {}}, handle)
            feishu = config.load()["settings"]["feishu"]
            self.assertEqual(len(feishu["channels"]), 1)
            self.assertEqual(feishu["channels"][0]["id"], "legacy")
            self.assertEqual(feishu["channels"][0]["url"], feishu["url"])

    def test_explicit_empty_feishu_channels_do_not_restore_legacy_channel(self):
        temp, paths = self.temp_config()
        with temp, paths:
            config.save({"settings": {"feishu": {
                "enabled": True,
                "url": "https://open.feishu.cn/open-apis/bot/v2/hook/test-token",
                "channels": [],
            }}, "instances": {}})
            self.assertEqual(config.load()["settings"]["feishu"]["channels"], [])

    def test_retired_event_is_removed_from_nested_feishu_channels(self):
        temp, paths = self.temp_config()
        with temp, paths:
            config.save({"settings": {"feishu": {"channels": [{
                "id": "ops", "events": {"activation_reminder": True},
            }]}}, "instances": {}})
            channel = config.load()["settings"]["feishu"]["channels"][0]
            self.assertNotIn("activation_reminder", channel["events"])
            self.assertTrue(channel["events"]["software_update"])

    def test_all_legacy_lines_are_startable(self):
        temp, paths = self.temp_config()
        with temp, paths:
            config.save({"instances": {
                str(iid): {"id": str(iid), "index": iid}
                for iid in range(1, 101)
            }})
            self.assertTrue(all(config.line_allowed(str(iid)) for iid in range(1, 101)))
            self.assertFalse(config.line_allowed("missing"))


class ConfiguredTimingTests(unittest.TestCase):
    def test_zero_long_and_inherited_timings_reach_the_engine(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("render_limits", Path(__file__).parents[1] / "engine/render.py")
        renderer = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(renderer)
        base = {"id": "1", "imsi": "001010000000000", "mcc": "001", "mnc": "01",
                "ami_secret": "secret", "local_addr": "192.0.2.1"}
        with patch.object(config, "internal_event_token", return_value="token"), \
                patch.object(config, "advertise_address", return_value="192.0.2.1"), \
                patch.object(config, "ice_advertise_address", return_value="192.0.2.1"):
            for seconds in (0, 1, 3600):
                sip = {"webrtc": {"enable": False}, "ring_timeout": seconds,
                       "vm_ring_seconds": seconds, "vm_max_seconds": seconds}
                rendered = config.render_instance_json({**base, "sip": sip}, {})
                context = renderer.build_context({**rendered, "local_addr": "192.0.2.1"})
                for key in ("ring_timeout", "vm_ring_seconds", "vm_max_seconds"):
                    self.assertEqual(context[key], seconds)
            rendered = config.render_instance_json(
                {**base, "sip": {"webrtc": {"enable": False}, "vm_max_seconds": None}},
                {"vm_max_seconds": 7200})
            self.assertEqual(rendered["sip"]["vm_max_seconds"], 7200)


if __name__ == "__main__":
    unittest.main()
