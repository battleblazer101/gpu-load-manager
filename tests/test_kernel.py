import json,subprocess,tempfile,unittest
from pathlib import Path
from unittest.mock import Mock
from workload_manager.kernel import initial_cursor,CURSOR_COMMAND

class KernelStartup(unittest.TestCase):
    def test_timeout_retry_then_success(self):
        with tempfile.TemporaryDirectory() as d:
            runner=Mock(side_effect=[subprocess.TimeoutExpired(CURSOR_COMMAND,30),subprocess.CompletedProcess(CURSOR_COMMAND,0,stdout=b'{"__CURSOR":"valid"}\n')])
            self.assertEqual(initial_cursor(d,runner=runner),"valid")
            self.assertEqual(runner.call_count,2)
            self.assertTrue(all(c.kwargs["timeout"]==30 for c in runner.call_args_list))
            log=[json.loads(line) for line in (Path(d)/"kernel_monitor_startup.jsonl").read_text().splitlines()]
            self.assertEqual([x["status"] for x in log],["TIMEOUT","READY"])
    def test_permanent_timeout_stops(self):
        with tempfile.TemporaryDirectory() as d:
            runner=Mock(side_effect=subprocess.TimeoutExpired(CURSOR_COMMAND,30))
            with self.assertRaises(subprocess.TimeoutExpired):initial_cursor(d,runner=runner)
            self.assertEqual(runner.call_count,2)
    def test_permission_failure_not_retried(self):
        with tempfile.TemporaryDirectory() as d:
            runner=Mock(side_effect=subprocess.CalledProcessError(1,CURSOR_COMMAND))
            with self.assertRaises(subprocess.CalledProcessError):initial_cursor(d,runner=runner)
            self.assertEqual(runner.call_count,1)
    def test_missing_cursor_stops(self):
        with tempfile.TemporaryDirectory() as d:
            runner=Mock(return_value=subprocess.CompletedProcess(CURSOR_COMMAND,0,stdout=b'{"__CURSOR":""}\n'))
            with self.assertRaises(ValueError):initial_cursor(d,runner=runner)
            self.assertEqual(runner.call_count,1)
