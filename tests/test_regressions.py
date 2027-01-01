"""Regression tests for bugs found in botyaradash.

Run with:  python -m unittest discover -s tests -v
(dependencies from requirements.txt must be installed)
"""

import io
import shutil
import sys
import tempfile
import time
import unittest
from collections import namedtuple
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rich.console import Console  # noqa: E402

from alerts import AlertManager  # noqa: E402
from collectors.battery import BatteryCollector  # noqa: E402
from collectors.cpu import CPUCollector  # noqa: E402
from collectors.disk import DiskCollector  # noqa: E402
from collectors.gpu import GPUCollector  # noqa: E402
from collectors.network import NetworkCollector  # noqa: E402
from collectors.process import ProcessCollector  # noqa: E402
from config import Config  # noqa: E402
from export import Exporter  # noqa: E402
from history import HistoryManager, ValueHistory  # noqa: E402
from i18n import get_language, set_language, t  # noqa: E402
import platform_utils  # noqa: E402
from ui.dashboard import DashboardRenderer  # noqa: E402
from ui.layouts import next_layout  # noqa: E402
from ui.themes import get_theme, next_theme  # noqa: E402
from ui.widgets import colored_percent, progress_bar, sparkline  # noqa: E402


def render_to_string(renderable, width=140):
    out = io.StringIO()
    Console(file=out, force_terminal=False, width=width).print(renderable)
    return out.getvalue()


def base_snapshot(**overrides):
    snap = {
        "cpu_percent": 1,
        "ram_percent": 1,
        "disks": [],
        "network_interfaces": [],
        "network_total": {},
        "gpus": [],
        "battery": {"available": False},
        "top_cpu": [],
        "top_mem": [],
        "process_total": 0,
        "system": {},
        "uptime": "1 day",
        "cpu_per_core": [],
        "cpu_freq_current": None,
        "cpu_freq_max": None,
        "cpu_per_core_freq": [],
        "cpu_temp": None,
        "cpu_logical_cores": 2,
        "cpu_physical_cores": 2,
    }
    snap.update(overrides)
    return snap


class TestConfigValidation(unittest.TestCase):
    def make_config(self, toml_text=None):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        cfg = Config()
        cfg._config_path = Path(tmp) / "config.toml"
        if toml_text is not None:
            cfg._config_path.write_text(toml_text, encoding="utf-8")
            cfg.load()
        return cfg

    def test_bad_toml_values_are_sanitized(self):
        cfg = self.make_config(
            'theme = "DRACULA"\n'
            'language = "RU"\n'
            "refresh_rate = 0\n"
            'bar_width = "wide"\n'
            "history_length = -5\n"
            'export_format = "CSV"\n'
            'alerts_enabled = "yes"\n'
            "unknown_key = 1\n"
        )
        self.assertEqual(cfg.get("theme"), "dracula")
        self.assertEqual(cfg.get("language"), "ru")
        self.assertEqual(cfg.get("refresh_rate"), 2.0)
        self.assertEqual(cfg.get("bar_width"), 20)
        self.assertGreaterEqual(cfg.get("history_length"), 1)
        self.assertEqual(cfg.get("export_format"), "csv")
        self.assertIs(cfg.get("alerts_enabled"), True)
        self.assertNotIn("unknown_key", cfg.to_dict())

    def test_set_validates_and_ignores_unknown_keys(self):
        cfg = self.make_config()
        cfg.set("language", 123)
        cfg.set("refresh_rate", -1)
        cfg.set("nope", 1)
        self.assertEqual(cfg.get("language"), "en")
        self.assertEqual(cfg.get("refresh_rate"), 2.0)
        self.assertNotIn("nope", cfg.to_dict())

    def test_save_load_roundtrip(self):
        cfg = self.make_config()
        cfg.set("theme", "nord")
        cfg.set("language", "ru")
        self.assertTrue(cfg.save())
        cfg2 = Config()
        cfg2._config_path = cfg.config_path
        cfg2.load()
        self.assertEqual(cfg2.get("theme"), "nord")
        self.assertEqual(cfg2.get("language"), "ru")


class TestCLI(unittest.TestCase):
    def invoke(self, args):
        import cli as cli_mod

        captured = {}

        class FakeApp:
            def __init__(self, overrides=None, save_on_exit=False):
                captured["overrides"] = overrides
                captured["save"] = save_on_exit

            def run(self):
                pass

        from click.testing import CliRunner

        with mock.patch("app.App", FakeApp):
            result = CliRunner().invoke(cli_mod.main, args)
        return result, captured

    def test_zero_values_are_not_ignored(self):
        result, captured = self.invoke(
            ["--export-interval", "0", "--processes", "0", "--bar-width", "0"]
        )
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertEqual(
            captured["overrides"],
            {"export_interval": 0, "process_count": 0, "bar_width": 0},
        )

    def test_flags_are_case_insensitive(self):
        result, captured = self.invoke(
            ["--theme", "DRACULA", "--lang", "RU", "--layout", "COMPACT",
             "--export", "CSV"]
        )
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertEqual(
            captured["overrides"],
            {"theme": "dracula", "language": "ru",
             "layout": "compact", "export_format": "csv"},
        )

    def test_nonpositive_refresh_rejected(self):
        for value in ("0", "-1"):
            result, captured = self.invoke(["--refresh", value])
            self.assertNotEqual(result.exit_code, 0)
            self.assertNotIn("overrides", captured)

    def test_negative_interval_rejected(self):
        result, _ = self.invoke(["--export-interval", "-5"])
        self.assertNotEqual(result.exit_code, 0)


class TestWidgetsAndHistory(unittest.TestCase):
    def setUp(self):
        self.theme = get_theme("default")

    def test_progress_bar_nan_is_empty_not_full(self):
        bar = progress_bar(float("nan"), self.theme, width=10)
        self.assertNotIn("█", bar)

    def test_progress_bar_bad_widths(self):
        for width in (0, -5, None, "wide"):
            bar = progress_bar(50, self.theme, width=width)
            self.assertIsInstance(bar, str)

    def test_sparkline_zero_width(self):
        result = sparkline([1, 2, 3], 0, "cyan")
        self.assertEqual(result, "[cyan][/cyan]")

    def test_sparkline_none_and_garbage_values(self):
        result = sparkline([1, None, "x", float("inf")], 10, "cyan")
        self.assertIsInstance(result, str)

    def test_colored_percent_none(self):
        self.assertIn("0.0%", colored_percent(None, self.theme))

    def test_history_ignores_bad_values(self):
        hist = ValueHistory(10)
        hist.push(None)
        hist.push("bad")
        hist.push(float("nan"))
        hist.push(5)
        self.assertEqual(hist.values(), [5.0])

    def test_history_maxlen_clamped(self):
        hist = ValueHistory(0)
        hist.push(1)
        hist.push(2)
        self.assertEqual(len(hist), 1)

    def test_manager_values_for_missing_name_does_not_create(self):
        manager = HistoryManager()
        self.assertEqual(manager.values("nope"), [])
        self.assertIsNone(manager.last("nope"))
        self.assertEqual(manager.keys(), [])


class TestExporter(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_uppercase_format_and_unique_filenames(self):
        exporter = Exporter(export_dir=Path(self.tmp), fmt="CSV")
        first = exporter.export_snapshot({"a": 1})
        second = exporter.export_snapshot({"a": 1})
        self.assertEqual(first.suffix, ".csv")
        self.assertEqual(second.suffix, ".csv")
        self.assertNotEqual(first, second)
        self.assertTrue(first.exists() and second.exists())

    def test_input_dict_not_mutated(self):
        exporter = Exporter(export_dir=Path(self.tmp), fmt="json")
        data = {"a": 1}
        exporter.export_snapshot(data)
        self.assertNotIn("export_time", data)

    def test_set_format_case_insensitive(self):
        exporter = Exporter(export_dir=Path(self.tmp), fmt="json")
        exporter.set_format("CSV")
        self.assertEqual(exporter.export_snapshot({"a": 1}).suffix, ".csv")
        exporter.set_format("bogus")  # ignored, keeps csv
        self.assertEqual(exporter.export_snapshot({"a": 1}).suffix, ".csv")


class TestCollectorsEdgeCases(unittest.TestCase):
    def test_battery_secsleft_none(self):
        fake = namedtuple("FB", ["percent", "secsleft", "power_plugged"])
        with mock.patch("collectors.battery.psutil.sensors_battery",
                        return_value=fake(50, None, False)):
            result = BatteryCollector().collect()
        self.assertTrue(result["available"])
        self.assertEqual(result["time_left"], "?")
        self.assertIsNone(result["seconds_left"])

    def test_battery_percent_none(self):
        fake = namedtuple("FB", ["percent", "secsleft", "power_plugged"])
        with mock.patch("collectors.battery.psutil.sensors_battery",
                        return_value=fake(None, 3600, False)):
            result = BatteryCollector().collect()
        self.assertEqual(result["percent"], 0)

    def test_network_counters_none(self):
        with mock.patch("collectors.network.psutil.net_io_counters",
                        side_effect=lambda pernic=False: None):
            result = NetworkCollector().collect()
        self.assertEqual(result["interfaces"], [])
        self.assertEqual(result["total"]["sent_speed_mbs"], 0)

    def test_network_loopback_exact_match(self):
        counter = namedtuple(
            "Cnt", ["bytes_sent", "bytes_recv", "packets_sent",
                    "packets_recv", "errin", "errout"])

        def fake(pernic=False):
            if pernic:
                return {
                    "lo": counter(0, 0, 0, 0, 0, 0),
                    "lo0": counter(0, 0, 0, 0, 0, 0),
                    "local0": counter(1, 2, 1, 1, 0, 0),
                    "eth0": counter(1, 2, 1, 1, 0, 0),
                }
            return counter(0, 0, 0, 0, 0, 0)

        with mock.patch("collectors.network.psutil.net_io_counters",
                        side_effect=fake), \
             mock.patch("collectors.network.psutil.net_if_addrs", return_value={}):
            names = [i["name"] for i in NetworkCollector().collect()["interfaces"]]
        self.assertEqual(names, ["local0", "eth0"])

    def test_process_none_name_does_not_truncate_list(self):
        class FakeProc:
            def __init__(self, info):
                self.info = info

        procs = [
            FakeProc({"pid": 5, "name": None, "cpu_percent": 1.0,
                      "memory_percent": 2.0, "status": None}),
            FakeProc({"pid": 6, "name": "good", "cpu_percent": 9.0,
                      "memory_percent": 1.0, "status": "running"}),
        ]
        with mock.patch("collectors.process.psutil.process_iter",
                        return_value=procs):
            result = ProcessCollector().collect()
        self.assertEqual(result["total_count"], 2)
        by_pid = {p["pid"]: p for p in result["top_cpu"]}
        self.assertEqual(by_pid[5]["name"], "?")
        self.assertEqual(by_pid[5]["status"], "?")

    def test_cpu_freq_none(self):
        freq = namedtuple("F", ["current", "min", "max"])(None, 0, 3000)
        with mock.patch("collectors.cpu.psutil.cpu_percent", return_value=1.0), \
             mock.patch("collectors.cpu.psutil.cpu_freq", return_value=freq), \
             mock.patch("collectors.cpu.get_cpu_freq_per_core", return_value=[]), \
             mock.patch("collectors.cpu.get_cpu_temp", return_value=None), \
             mock.patch("collectors.cpu.psutil.cpu_count", return_value=2):
            result = CPUCollector().collect()
        self.assertIsNone(result["freq_current"])

    def test_gpu_none_fields_keep_gpu(self):
        gpu = GPUCollector.__new__(GPUCollector)
        gpu._available = True
        fake_gpu = namedtuple(
            "G", ["id", "name", "load", "memoryUsed", "memoryTotal",
                  "temperature", "driver"])(0, "RTX", None, None, 100, None, "1")

        class FakeUtil:
            @staticmethod
            def getGPUs():
                return [fake_gpu]

        gpu._gputil = FakeUtil
        result = gpu.collect()
        self.assertTrue(result["available"])
        self.assertEqual(result["gpus"][0]["load_percent"], 0)

    def test_disk_type_cached_and_mountpoints_deduped(self):
        part = namedtuple("P", ["device", "mountpoint", "fstype", "opts"])
        usage = namedtuple("U", ["total", "used", "free", "percent"])(100, 50, 50, 50.0)
        calls = []

        def fake_type(device):
            calls.append(device)
            return "SSD"

        parts = [
            part("/dev/sda1", "/", "ext4", "rw"),
            part("/dev/mapper/root", "/", "ext4", "rw"),  # duplicate mount
        ]
        with mock.patch("collectors.disk.psutil.disk_partitions", return_value=parts), \
             mock.patch("collectors.disk.psutil.disk_usage", return_value=usage), \
             mock.patch("collectors.disk.psutil.disk_io_counters", return_value=None), \
             mock.patch("collectors.disk.get_disk_type", side_effect=fake_type), \
             mock.patch("collectors.disk.get_os_name", return_value="linux"):
            collector = DiskCollector()
            first = collector.collect()
            collector.collect()
        self.assertEqual(len(first["disks"]), 1)
        self.assertEqual(len(calls), 1)  # cached across refreshes


class TestPlatformDiskTypes(unittest.TestCase):
    def run_macos(self, output):
        result = namedtuple("R", ["stdout"])(output)
        with mock.patch.object(platform_utils.subprocess, "run", return_value=result):
            return platform_utils._get_disk_type_macos("/dev/disk0")

    def test_macos_nvme_beats_solid_state(self):
        self.assertEqual(
            self.run_macos("Solid State: Yes\nProtocol: NVMExpress"), "NVMe")

    def test_macos_rotational(self):
        self.assertEqual(self.run_macos("Rotational: Yes"), "HDD")
        self.assertEqual(self.run_macos("Rotational: No\nSolid State: Yes"), "SSD")

    def test_windows_uses_specific_drive_letter(self):
        seen = {}

        def fake_run(cmd, **kwargs):
            seen["cmd"] = cmd
            return namedtuple("R", ["stdout", "returncode"])("SSD\n", 0)

        with mock.patch.object(platform_utils.subprocess, "run", side_effect=fake_run):
            result = platform_utils._get_disk_type_windows("C:\\")
        self.assertEqual(result, "SSD")
        self.assertIn("DriveLetter 'C'", seen["cmd"][-1])

    def test_windows_rejects_non_drive_device(self):
        with mock.patch.object(platform_utils.subprocess, "run") as run:
            result = platform_utils._get_disk_type_windows("C'; evil")
        self.assertEqual(result, "Unknown")
        run.assert_not_called()


class TestI18nThemesLayouts(unittest.TestCase):
    def tearDown(self):
        set_language("en")

    def test_language_case_and_locale(self):
        set_language("RU")
        self.assertEqual(get_language(), "ru")
        self.assertEqual(t("cpu"), "ЦП (CPU)")
        set_language("en-US")
        self.assertEqual(get_language(), "en")
        set_language(123)  # ignored, no crash
        self.assertEqual(get_language(), "en")

    def test_theme_case_insensitive(self):
        self.assertEqual(get_theme("DRACULA").name, "dracula")
        self.assertEqual(next_theme("DRACULA"), "monokai")
        self.assertEqual(get_theme(None).name, "default")
        self.assertEqual(get_theme(["x"]).name, "default")

    def test_layout_case_insensitive(self):
        self.assertEqual(next_layout("FULL"), "compact")


class TestAlerts(unittest.TestCase):
    def test_bad_thresholds_fall_back_to_defaults(self):
        class StubConfig:
            def __init__(self):
                self.data = {
                    "alerts_enabled": True,
                    "alert_cpu_threshold": None,
                    "alert_ram_threshold": "x",
                    "alert_disk_threshold": None,
                    "alert_temp_threshold": None,
                }

            def get(self, key):
                return self.data.get(key)

            def set(self, key, value):
                self.data[key] = value

        manager = AlertManager(StubConfig())
        alerts = manager.check_all({
            "cpu_percent": 99,
            "ram_percent": None,
            "disks": [{"percent": 99, "mountpoint": "/"}],
            "cpu_temp": "hot",
        })
        sources = {a.source for a in alerts}
        self.assertIn("cpu", sources)
        self.assertIn("disk_/", sources)

    def test_toggle_persists_to_config(self):
        cfg = Config()
        manager = AlertManager(cfg)
        self.assertFalse(manager.toggle())
        self.assertIs(cfg.get("alerts_enabled"), False)


class TestDashboardMarkupEscaping(unittest.TestCase):
    def setUp(self):
        self.cfg = Config()
        self.hist = HistoryManager()

    def render(self, snap, tab=1, status=None, alerts=None):
        renderer = DashboardRenderer(self.cfg, self.hist)
        renderer.current_tab = tab
        if status:
            renderer.set_status(status)
        return render_to_string(renderer.render(snap, alerts or []))

    def test_process_name_with_markup_tags(self):
        snap = base_snapshot(
            top_cpu=[{"pid": 1, "name": "proc[/bold]name", "cpu_percent": 1,
                      "memory_percent": 1, "status": "sleeping"}],
            top_mem=[{"pid": 2, "name": "[kthread]abc", "cpu_percent": 1,
                      "memory_percent": 1, "status": "running"}],
        )
        text = self.render(snap, tab=5)
        self.assertIn("proc[/bold]name", text)
        self.assertIn("[kthread]abc", text)

    def test_status_message_with_markup(self):
        text = self.render(base_snapshot(), status="Exported to /tmp/[/bold]x")
        self.assertIn("[/bold]", text)

    def test_system_info_and_mountpoint(self):
        snap = base_snapshot(
            system={"hostname": "[red]evil", "os": "Linux [x]", "arch": "x86_64",
                    "processor": "CPU [0]", "python": "3.11", "uptime": "1 day"},
            disks=[{"mountpoint": "/media/[red]data[/red]", "device": "/dev/sda1",
                    "fstype": "ext4", "disk_type": "SSD", "percent": 1,
                    "used_gb": 1, "total_gb": 2}],
        )
        text_all = self.render(snap, tab=1) + self.render(snap, tab=3)
        self.assertIn("[red]evil", text_all)

    def test_all_tabs_render_with_hostile_snapshot(self):
        snap = base_snapshot(
            disks=[{"mountpoint": "/media/[", "device": "x[/]", "fstype": "[f]",
                    "disk_type": "[SSD]", "percent": None,
                    "used_gb": 1, "total_gb": 2}],
            network_interfaces=[{"name": "eth[/]", "ip_addresses": ["[1]"],
                                 "sent_speed_mbs": None, "recv_speed_mbs": "x",
                                 "sent_total_mb": None, "recv_total_mb": None}],
            network_total={"sent_speed_mbs": None, "recv_speed_mbs": None,
                           "sent_total_mb": None, "recv_total_mb": None},
            gpus=[{"id": 0, "name": "GPU[/x]", "load_percent": None,
                   "temperature": None, "memory_percent": None}],
            battery={"available": True, "percent": None, "plugged": False,
                     "status": "[hack]", "time_left": "[/]"},
            top_cpu=[{"pid": "x", "name": None, "cpu_percent": None,
                      "memory_percent": None, "status": None}],
            top_mem=[],
            cpu_per_core=[None],
            cpu_per_core_freq=[None],
            cpu_temp=None,
            disk_io={"read_mb_s": None, "write_mb_s": "x"},
        )
        for tab in (1, 2, 3, 4, 5):
            self.render(snap, tab=tab)

    def test_show_per_core_from_config(self):
        cfg = Config()
        cfg.set("show_per_core_cpu", True)
        self.assertTrue(DashboardRenderer(cfg, HistoryManager()).show_per_core)


class _StubConfig:
    def __init__(self, values=None):
        self.values = values or {}

    def get(self, key):
        return self.values.get(key)

    def set(self, key, value):
        self.values[key] = value


class TestAppLogic(unittest.TestCase):
    def make_app(self):
        from app import App

        return App.__new__(App)

    def test_auto_export_not_immediate(self):
        app = self.make_app()
        app._config = _StubConfig({"export_interval": 60})
        app._exporter = mock.MagicMock()
        app._last_export_time = time.monotonic()
        app._auto_export({})
        app._exporter.export_snapshot.assert_not_called()

        app._last_export_time = time.monotonic() - 61
        app._auto_export({})
        app._exporter.export_snapshot.assert_called_once()

    def test_collect_all_survives_failing_collectors(self):
        class Boom:
            def collect(self):
                raise RuntimeError("boom")

        app = self.make_app()
        app._cpu = app._memory = app._disk = app._network = Boom()
        app._system = app._process = Boom()
        app._gpu = None
        app._battery = None
        app._config = _StubConfig({"show_processes": True})

        snapshot = app._collect_all()
        self.assertEqual(snapshot["cpu_percent"], 0)
        self.assertEqual(snapshot["disks"], [])
        self.assertEqual(snapshot["top_cpu"], [])
        self.assertEqual(snapshot["battery"], {"available": False})
        self.assertEqual(snapshot["uptime"], "?")

    def test_show_processes_false_skips_process_collector(self):
        class Boom:
            def collect(self):
                raise RuntimeError("boom")

        class ProcBoom:
            called = False

            def collect(self):
                ProcBoom.called = True
                raise RuntimeError("boom")

        app = self.make_app()
        app._cpu = app._memory = app._disk = app._network = Boom()
        app._system = Boom()
        app._process = ProcBoom()
        app._gpu = None
        app._battery = None
        app._config = _StubConfig({"show_processes": False})

        snapshot = app._collect_all()
        self.assertFalse(ProcBoom.called)
        self.assertEqual(snapshot["top_cpu"], [])
        self.assertEqual(snapshot["process_total"], 0)


@unittest.skipIf(sys.platform == "win32", "unix-only stdin handling")
class TestHotkeyEOF(unittest.TestCase):
    def test_no_busy_loop_at_eof(self):
        from hotkeys import KeyReader

        calls = {"n": 0}
        with mock.patch.object(sys, "stdin", io.StringIO("")):
            reader = KeyReader()
            original = reader._read_key_blocking

            def counting():
                calls["n"] += 1
                return original()

            reader._read_key_blocking = counting
            reader.start()
            try:
                time.sleep(0.3)
            finally:
                reader.stop()
        # Was ~130k reads in 0.3s (100% CPU core) before the fix.
        self.assertLess(calls["n"], 100)


if __name__ == "__main__":
    unittest.main()
