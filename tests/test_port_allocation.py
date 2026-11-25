import os
import tempfile
import unittest
from unittest.mock import patch

from control.app import config


class PortAllocationTests(unittest.TestCase):
    def test_container_mode_does_not_probe_the_control_network_namespace(self):
        block = config._alloc_ports(0)
        with patch.dict(os.environ, {"MDD_CONTAINER_STACK": "1"}), \
                patch.object(config, "_host_port_free") as probe:
            self.assertTrue(config._block_free(block, set()))
        probe.assert_not_called()

    def test_rtp_collision_rejects_the_whole_block(self):
        block = config._alloc_ports(0)
        occupied = block["rtp_start"] + 1
        with patch.object(config, "_host_port_free",
                          side_effect=lambda port: port != occupied):
            self.assertFalse(config._block_free(block, set()))

    def test_new_blocks_use_the_compact_rtp_span(self):
        block = config._alloc_ports(0)
        self.assertEqual(block["rtp_span"], config.DEFAULT_RTP_SPAN)
        self.assertEqual(config.rtp_span(block), 12)
        self.assertEqual(len(config._block_ports(block)), 15)

    def test_saved_blocks_without_span_keep_legacy_width(self):
        block = {key: value for key, value in config._alloc_ports(0).items()
                 if key != "rtp_span"}
        self.assertEqual(config.rtp_span(block), config.LEGACY_RTP_SPAN)
        self.assertIn(block["rtp_start"] + 59, config._block_ports(block))

    def test_the_softphone_takes_no_host_port(self):
        # It reaches the engine through the control surface relay, so neither a new block nor
        # the reservation of a block saved by an older version holds a port for it.
        self.assertNotIn("webrtc", config._alloc_ports(0))
        saved = {**config._alloc_ports(0), "webrtc": 8089}
        self.assertNotIn(8089, config._block_ports(saved))
        with patch.object(config, "_host_port_free", lambda port: port != 8089):
            self.assertTrue(config._block_free(saved, set()))

    def test_rendered_instance_has_no_softphone_listen_address(self):
        base = {
            "id": "1", "imsi": "001010000000001", "mcc": "001", "mnc": "01",
            "imei": "123456789012345", "ami_secret": "secret",
            "sip": {"listen_addr": "0.0.0.0", "webrtc": {"password": "password"}},
            "ports": config._alloc_ports(0),
        }
        with tempfile.TemporaryDirectory() as temp, \
                patch.object(config, "DATA_DIR", temp), \
                patch.object(config, "CONFIG_PATH", os.path.join(temp, "config.yaml")):
            rendered = config.render_instance_json(base, config.DEFAULTS["settings"])
        self.assertNotIn("listen_addr", rendered["sip"])
        self.assertNotIn("port", rendered["sip"]["webrtc"])

    def test_rendered_rtp_end_matches_the_effective_span(self):
        base = {
            "id": "1", "imsi": "001010000000001", "mcc": "001", "mnc": "01",
            "imei": "123456789012345", "ami_secret": "secret",
            "sip": {"webrtc": {"password": "password"}},
        }
        with tempfile.TemporaryDirectory() as temp, \
                patch.object(config, "DATA_DIR", temp), \
                patch.object(config, "CONFIG_PATH", os.path.join(temp, "config.yaml")):
            compact = {**base, "ports": config._alloc_ports(0)}
            rendered = config.render_instance_json(compact, config.DEFAULTS["settings"])
            self.assertEqual(rendered["rtp_end"], rendered["rtp_start"] + 11)

            legacy_ports = {key: value for key, value in config._alloc_ports(0).items()
                            if key != "rtp_span"}
            legacy = {**base, "ports": legacy_ports}
            rendered = config.render_instance_json(legacy, config.DEFAULTS["settings"])
            self.assertEqual(rendered["rtp_end"], rendered["rtp_start"] + 59)


class UnrestrictedPortAllocationTests(unittest.TestCase):
    def test_hundreds_of_lines_get_distinct_legal_ports(self):
        data = {"instances": {}}
        used = set()
        with patch.object(config, "_host_port_free", return_value=True):
            for index in range(510):
                block = config.alloc_ports_auto(data)
                ports = config._block_ports(block)
                self.assertFalse(ports & used)
                self.assertTrue(all(1 <= port <= 65535 for port in ports))
                self.assertEqual(block["rtp_end"], block["rtp_start"] + 11)
                data["instances"][str(index)] = {"ports": block}
                used.update(ports)

    def test_host_listeners_and_saved_ranges_are_skipped(self):
        saved = config._alloc_ports(0)
        data = {"instances": {"old": {"ports": saved}}}
        with patch.dict(os.environ, {"MDD_CONTAINER_STACK": "0"}), \
                patch.object(config, "_host_port_free", side_effect=lambda p: p != 10012):
            block = config.alloc_ports_auto(data)
        self.assertEqual(block["rtp_start"], 10013)
        self.assertFalse(config._block_ports(block) & config._block_ports(saved))

    def test_reallocation_excludes_its_own_ports(self):
        with patch.object(config, "_host_port_free", return_value=True):
            original = config.alloc_ports_auto({"instances": {}})
            again = config.alloc_ports_auto({"instances": {"1": {"ports": original}}}, "1")
        self.assertEqual(original, again)

    def test_manual_sip_accepts_both_protocol_edges(self):
        for port in (1, 65535):
            with self.subTest(port=port), patch.object(config, "_host_port_free", return_value=True):
                block = config.ports_from_sip_base({"instances": {}}, port)
                self.assertEqual(block["sip_udp"], port)
                self.assertEqual(len(config._block_ports(block)), 15)
        for port in (0, -1, 65536, True, "5060"):
            with self.subTest(port=port), self.assertRaises(ValueError):
                config.ports_from_sip_base({"instances": {}}, port)

    def test_exhaustion_is_finite_and_wraps_to_lower_ports(self):
        with patch.object(config, "_reserved_ports", return_value=set(range(1, 65536))):
            with self.assertRaisesRegex(ValueError, "no free"):
                config.alloc_ports_auto({"instances": {}})
        with patch.object(config, "_reserved_ports", return_value=set(range(20, 65536))), \
                patch.object(config, "_host_port_free", return_value=True):
            self.assertLess(config.alloc_ports_auto({"instances": {}})["rtp_end"], 20)

    def test_service_ports_do_not_fragment_the_last_free_rtp_pool(self):
        free = set(range(1, 13)) | {5038, 5060, 10000}
        with patch.object(config, "_reserved_ports", return_value=set(range(1, 65536)) - free), \
                patch.object(config, "_host_port_free", return_value=True):
            block = config.alloc_ports_auto({"instances": {}})
        self.assertEqual((block["rtp_start"], block["rtp_end"]), (1, 12))
        self.assertEqual(config._block_ports(block), free)

    def test_rtp_span_can_exceed_sixty_but_cannot_overflow_a_port(self):
        self.assertEqual(config.rtp_span({"rtp_start": 10000, "rtp_span": 1000}), 1000)
        self.assertEqual(config.rtp_span({"rtp_start": 65535, "rtp_span": 1}), 1)
        for span in (0, 2):
            with self.subTest(span=span), self.assertRaises(ValueError):
                config.rtp_span({"rtp_start": 65535, "rtp_span": span})


if __name__ == "__main__":
    unittest.main()
