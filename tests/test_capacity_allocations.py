"""Port capacity ends at the protocol range, not a product-sized slot table."""
import unittest
from unittest.mock import Mock, patch

from host import mdd_orchestrator
from runtime import hardware


class XrayAllocationTests(unittest.TestCase):
    def make_app(self):
        app = mdd_orchestrator.Orchestrator.__new__(mdd_orchestrator.Orchestrator)
        app._xray_ports = {}
        app._xray_inbounds, app._xray_outbounds, app._xray_rules = [], [], []
        return app

    def test_more_than_one_thousand_nodes_and_stable_reuse(self):
        app = self.make_app()
        with patch.object(mdd_orchestrator, "xray_outbound", return_value={}):
            for index in range(1100):
                app.xray_bridge_outbound({}, str(index), str(index))
            first = app._xray_ports["0"]
            self.assertEqual(app.xray_bridge_outbound({}, "0", "0")["server_port"], first)
        ports = list(app._xray_ports.values())
        self.assertEqual(len(set(ports)), 1100)
        self.assertTrue(all(1 <= port <= 65535 for port in ports))
        self.assertEqual(len(app._xray_inbounds), 1100)

    def test_full_port_space_raises_instead_of_looping(self):
        app = self.make_app()
        app._xray_ports = {str(port): port for port in range(1, 65536)}
        with self.assertRaisesRegex(RuntimeError, "no free Xray"):
            app.xray_bridge_outbound({}, "new", "new")


class VpcdAllocationTests(unittest.TestCase):
    def test_container_runtime_allocates_past_sixty_four_and_wraps_legally(self):
        modems = [{"id": str(index)} for index in range(220)]
        with patch.object(hardware.Path, "mkdir"), patch.object(hardware.shutil, "copyfile"):
            config = hardware.HardwareSupervisor.render_reader_config(Mock(), modems)
        ports = [modem["base_port"] for modem in modems]
        self.assertEqual(len(set(ports)), 220)
        self.assertTrue(all(1 <= port <= 65535 - hardware.VPCD_SLOTS + 1 for port in ports))
        self.assertEqual(config.count("FRIENDLYNAME"), 220)

    def test_container_runtime_reports_protocol_exhaustion(self):
        modems = [{"id": str(index)} for index in range(256)]
        with patch.object(hardware.Path, "mkdir"), patch.object(hardware.shutil, "copyfile"), \
                self.assertRaisesRegex(RuntimeError, "no free VPCD"):
            hardware.HardwareSupervisor.render_reader_config(Mock(), modems)


if __name__ == "__main__":
    unittest.main()
