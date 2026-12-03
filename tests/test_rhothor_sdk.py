#!/usr/bin/env python3
"""
Unit Test Suite for Rhothor SDK & Simulator
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from sdk.python.rhothor import (
    RhothorController, RhothorError,
    ERR_OK, ERR_DATA, ERR_JOB, LIST_START, AUTO_START
)


class TestRhothorSDK(unittest.TestCase):

    def setUp(self):
        self.galvo = RhothorController(serial_nr=4281, name="LPKF", simulate=True)
        self.galvo.connect()

    def tearDown(self):
        self.galvo.disconnect()

    def test_connection_and_info(self):
        info = self.galvo.get_device_info()
        self.assertEqual(info["serial"], 4281)
        self.assertEqual(info["name"], "LPKF")
        self.assertEqual(info["field_size_mm"], 201.65)
        self.assertEqual(info["max_speed_mm_s"], 6000.0)
        self.assertEqual(info["scanner_delay_us"], 60)

    def test_speed_configuration(self):
        self.galvo.set_speed(mark_speed=2000.0, jump_speed=5500.0)
        self.assertEqual(self.galvo.current_mark_speed, 2000.0)
        self.assertEqual(self.galvo.current_jump_speed, 5500.0)
        self.assertEqual(self.galvo.sim.mark_speed, 2000.0)
        self.assertEqual(self.galvo.sim.jump_speed, 5500.0)

    def test_deferred_speed_and_delays_on_list_open(self):
        # Configure before list_open
        self.galvo.set_speed(mark_speed=1800.0, jump_speed=4800.0)
        self.galvo.set_laser_delays(gate_on_delay_us=45, gate_off_delay_us=45)
        self.galvo.set_offsets(1.0, 2.0)

        # Ensure parameters are stored on controller
        self.assertEqual(self.galvo.current_mark_speed, 1800.0)
        self.assertEqual(self.galvo.current_jump_speed, 4800.0)
        self.assertEqual(self.galvo.current_laser_delays, (45, 45))
        self.assertEqual(self.galvo.current_offsets, (1.0, 2.0, 0.0))

        # Open and execute list
        self.galvo.list_open(LIST_START)
        self.assertTrue(self.galvo.is_list_open)
        self.galvo.jump_to(0, 0)
        self.galvo.line_to(10, 10)
        self.galvo.list_close()
        self.assertFalse(self.galvo.is_list_open)

    def test_invalid_speed_raises_error(self):
        with self.assertRaises(RhothorError):
            self.galvo.set_speed(mark_speed=-500.0)

    def test_list_buffering_and_shapes(self):
        self.galvo.list_open(LIST_START)
        self.galvo.mark_rectangle(0, 0, 40, 40)
        self.galvo.mark_circle(0, 0, 15)
        self.galvo.list_close()

        stats = self.galvo.get_simulation_stats()
        self.assertGreater(stats["total_mark_distance_mm"], 200.0)
        self.assertGreater(stats["estimated_time_seconds"], 0.0)

    def test_3d_motion(self):
        self.galvo.list_open(LIST_START)
        self.galvo.jump_to_3d(0, 0, 10.0)
        self.galvo.line_to_3d(10.0, 10.0, 20.0)
        self.galvo.list_close()

        self.assertEqual(self.galvo.sim.current_x, 10.0)
        self.assertEqual(self.galvo.sim.current_y, 10.0)
        self.assertEqual(self.galvo.sim.current_z, 20.0)

    def test_dsp_firmware_version(self):
        v = self.galvo.get_version()
        self.assertIn("v7.5", v)

    def test_reconnect_sequence(self):
        self.galvo.disconnect()
        self.assertFalse(self.galvo.is_connected)
        self.galvo.connect()
        self.assertTrue(self.galvo.is_connected)
        self.galvo.list_open(LIST_START)
        self.galvo.jump_to(0, 0)
        self.galvo.list_close()

    def test_speed_clamping_to_hardware_max(self):
        self.galvo.max_speed = 2000.0
        self.galvo.set_speed(mark_speed=3000.0, jump_speed=5000.0)
        self.assertLessEqual(self.galvo.current_mark_speed, 2000.0)
        self.assertLessEqual(self.galvo.current_jump_speed, 2000.0)

    def test_digital_io_and_latch_pulse(self):
        self.galvo.set_io(0x55, 0xFF)
        self.assertEqual(self.galvo.get_io(), 0x55)
        self.galvo.send_latch_pulse(pin_bit=0)
        self.assertEqual(self.galvo.get_io(), 0x54)

    def test_individual_io_ports(self):
        # Test set_io_port for each of the 7 ports
        self.galvo.set_all_io_ports(False)
        self.assertEqual(self.galvo.get_io(), 0x00)

        for port in range(1, 8):
            self.galvo.set_io_port(port, True)
            self.assertEqual(self.galvo.get_io(), 1 << (port - 1))
            ports_state = self.galvo.get_io_ports()
            self.assertTrue(ports_state[port])
            self.galvo.set_io_port(port, False)
            self.assertEqual(self.galvo.get_io(), 0x00)

        # Test set_all_io_ports
        self.galvo.set_all_io_ports(True)
        self.assertEqual(self.galvo.get_io() & 0x7F, 0x7F)
        self.galvo.set_all_io_ports(False)
        self.assertEqual(self.galvo.get_io() & 0x7F, 0x00)

    def test_fiber_laser_sync_and_emission(self):
        # Configure 50 kHz on Oscillator 3
        self.galvo.set_laser_frequency(frequency_khz=50.0, pulse_width_us=3.0)
        self.assertIn(3, self.galvo.current_oscillators)
        period, width = self.galvo.current_oscillators[3]
        self.assertAlmostEqual(period, 20.0)
        self.assertAlmostEqual(width, 3.0)

        # Test emission sequence
        self.galvo.test_laser_emission(duration_s=0.05, frequency_khz=50.0, pulse_width_us=3.0)
        # All outputs must be safe OFF after emission test
        self.assertEqual(self.galvo.get_io() & 0x7F, 0x00)

        # Verify Latch pulse returns IO5 (bit 4) to LOW (0)
        self.galvo.send_latch_pulse(pin_bit=4)
        self.assertEqual(self.galvo.get_io() & (1 << 4), 0)

        # Verify list_open(1, enable_laser_io=True) enables IO4 (EE), IO6 (Gate), IO7 (Sync)
        # while keeping IO5 (Latch) strictly LOW (0)
        self.galvo.list_open(LIST_START, enable_laser_io=True)
        io_state = self.galvo.get_io()
        self.assertTrue(io_state & (1 << 3))   # IO4 (Pin 18 EE/MO) HIGH
        self.assertFalse(io_state & (1 << 4))  # IO5 (Pin 9 Latch) MUST BE LOW!
        self.assertTrue(io_state & (1 << 5))   # IO6 (Pin 19 Gate) HIGH
        self.assertTrue(io_state & (1 << 6))   # IO7 (Pin 20 Sync) HIGH
        self.galvo.list_close()

        # Verify list_open(1, enable_laser_io=False) keeps all laser IOs LOW (Red Frame / Motion Test)
        self.galvo.list_open(LIST_START, enable_laser_io=False)
        self.assertEqual(self.galvo.get_io() & 0x78, 0x00)
        self.galvo.list_close()

    def test_auto_device_discovery(self):
        # Test get_available_devices
        devs = self.galvo.get_available_devices()
        self.assertIsInstance(devs, list)
        self.assertIn(4281, devs)

        # Test connect with serial_nr=None (auto-detection)
        auto_galvo = RhothorController(serial_nr=None, name="AutoDevice", simulate=True)
        auto_galvo.connect()
        self.assertTrue(auto_galvo.is_connected)
        self.assertEqual(auto_galvo.serial_nr, 4281)
        auto_galvo.disconnect()

        # Test connect with a different hardware serial (e.g. 5604)
        new_galvo = RhothorController(serial_nr=5604, name="Newson5604", simulate=True)
        new_galvo.connect()
        self.assertTrue(new_galvo.is_connected)
        self.assertEqual(new_galvo.serial_nr, 5604)
        new_galvo.disconnect()


if __name__ == "__main__":
    unittest.main()
