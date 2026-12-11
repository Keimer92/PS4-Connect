import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from psxconnect import bridge, singleton


class SingletonTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name) / "state" / "bridge.lock"

    def tearDown(self):
        self._tmp.cleanup()

    def test_lock_is_exclusive(self):
        first = singleton.acquire("bridge", self.path)
        self.assertIsNotNone(first)
        self.assertTrue(self.path.exists())
        self.assertIsNone(singleton.acquire("bridge", self.path))
        self.assertTrue(singleton.is_running("bridge", self.path))
        self.assertEqual(singleton.owner_pid("bridge", self.path), os.getpid())
        first.release()
        self.assertFalse(singleton.is_running("bridge", self.path))

    def test_can_reacquire_after_release(self):
        first = singleton.acquire("bridge", self.path)
        self.assertIsNotNone(first)
        first.release()
        second = singleton.acquire("bridge", self.path)
        self.assertIsNotNone(second)
        second.release()

    def test_missing_lock_is_not_running(self):
        self.assertFalse(singleton.is_running("bridge", self.path))
        self.assertIsNone(singleton.owner_pid("bridge", self.path))

    def test_context_manager(self):
        with singleton.InstanceLock("bridge", self.path):
            self.assertTrue(singleton.is_running("bridge", self.path))
        self.assertFalse(singleton.is_running("bridge", self.path))

    def test_gui_and_bridge_locks_are_independent(self):
        gui = singleton.acquire("gui", self.path.parent / "gui.lock")
        self.assertIsNotNone(gui)
        daemon = singleton.acquire("bridge", self.path)
        self.assertIsNotNone(daemon)
        daemon.release()
        gui.release()


class BridgeLockTests(unittest.TestCase):
    def test_daemon_refuses_second_instance(self):
        with mock.patch.object(singleton, "acquire", return_value=None):
            self.assertEqual(bridge.run_daemon(), 3)

    def test_run_refuses_second_instance(self):
        with mock.patch.object(singleton, "acquire", return_value=None):
            self.assertEqual(bridge.run(), 3)


if __name__ == "__main__":
    unittest.main()
