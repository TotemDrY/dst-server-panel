"""Run from panel/backend with .venv/bin/python -m unittest discover -s tests."""
import io
import os
import subprocess
import tarfile
import tempfile
import unittest
from datetime import datetime
from unittest.mock import patch

from app import audit, config, db
from app.dst import activation, catalog, paths, players, process, scheduler, updater, worldsettings
from app.routers import cluster as cluster_router


class MaintenanceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.old_connection = db._conn
        db._conn = None
        self.addCleanup(self.restore_connection)
        self.patch(patch.multiple(config,
            DATA_DIR=os.path.join(self.temp.name, "data"),
            BACKUP_DIR=os.path.join(self.temp.name, "backups"),
            CONFIG_BAK_DIR=os.path.join(self.temp.name, "config_backups"),
            KLEI_DIR=os.path.join(self.temp.name, "klei"),
            TEMPLATE_DIR=os.path.join(self.temp.name, "templates"),
            DB_PATH=os.path.join(self.temp.name, "panel.db"),
            CONFIG_PATH=os.path.join(self.temp.name, "config.json"),
            _config_cache=None))
        db.conn()

    def restore_connection(self):
        if db._conn is not None:
            db._conn.close()
        db._conn = self.old_connection

    def patch(self, mock):
        mock.start()
        self.addCleanup(mock.stop)

    def test_steamcmd_bootstrap_from_clean_directory(self):
        payload = io.BytesIO()
        with tarfile.open(fileobj=payload, mode="w:gz") as archive:
            content = b"#!/bin/sh\n"
            info = tarfile.TarInfo("steamcmd.sh")
            info.size = len(content)
            archive.addfile(info, io.BytesIO(content))
        payload.seek(0)
        executable = os.path.join(self.temp.name, "steamcmd", "steamcmd.sh")
        with patch.multiple(config, STEAMCMD=executable), \
                patch("urllib.request.urlopen", return_value=payload) as download:
            updater._ensure_steamcmd()
        self.assertTrue(os.path.isfile(executable) and os.access(executable, os.X_OK))
        with open(executable, "rb") as f:
            self.assertEqual(f.read(), b"#!/bin/sh\n")
        download.assert_called_once()

    def test_player_history_updates_identity_and_scopes_clusters(self):
        players.record_online("Test_A", [{"userid": "KU_one", "name": "Old", "ping": 30}])
        players.record_online("Test_A", [{"userid": "KU_one", "name": "New", "ping": 50}])
        players.record_online("Test_A", [{"userid": "KU_two", "name": "Second", "ping": 20}])
        rows = players.history("Test_A")
        self.assertEqual(len(rows), 2)
        first = next(row for row in rows if row["userid"] == "KU_one")
        self.assertEqual(first["name"], "New")
        self.assertEqual(first["ping"], 50)
        self.assertLessEqual(first["first_seen"], first["last_seen"])
        self.assertEqual(players.history("Test_A", "second")[0]["userid"], "KU_two")
        self.assertEqual(players.history("Test_B"), [])

    def test_audit_records_result_without_request_body(self):
        audit.record("host", "重启服务器", "POST", "/api/server/restart", 202)
        audit.record("operator", "删除存档", "DELETE", "/api/saves/cluster/Test_A", 400)
        rows = audit.recent()
        self.assertEqual(rows[0]["action"], "删除存档")
        self.assertFalse(rows[0]["success"])
        self.assertTrue(rows[1]["success"])
        self.assertNotIn("body", rows[0])

    def test_first_empty_save_creation_flow(self):
        self.assertEqual(paths.list_local_clusters(), [])
        created = cluster_router.create(cluster_router.CreateBody(dir="FirstWorld", name="第一个世界"))
        cluster_router.activate(cluster_router.ActivateBody(dir=created["dir"]))
        current = cluster_router.get_ini("FirstWorld", {"permissions": ["settings.edit"]})
        cluster_router.put_ini(cluster_router.IniBody(cluster="FirstWorld", revision=current["revision"], values={
            "NETWORK.cluster_name": "第一个世界",
            "NETWORK.cluster_password": "secret",
            "GAMEPLAY.max_players": 8,
            "GAMEPLAY.game_mode": "survival",
        }), {"permissions": ["settings.edit"]})
        self.assertEqual(config.get("cluster_name"), "FirstWorld")
        root = paths.resolve_cluster_dir("FirstWorld")
        self.assertTrue(os.path.isdir(os.path.join(root, "Master")))
        self.assertTrue(os.path.isdir(os.path.join(root, "Caves")))
        saved = cluster_router.get_ini("FirstWorld", {"permissions": ["settings.edit"]})
        values = {row["key"]: row["value"] for row in saved["fields"]}
        self.assertEqual(values["cluster_name"], "第一个世界")
        self.assertEqual(values["max_players"], "8")
        self.assertEqual(saved["connection_password"], "secret")

    def test_catalog_detects_external_game_update(self):
        with patch("app.dst.catalog.installed_build_id", return_value="200"), \
                patch("app.dst.catalog.metadata", return_value={"build_id": "100"}), \
                patch("app.dst.catalog._refresh", return_value={"meta": {}, "output": ""}) as refresh:
            self.assertTrue(catalog.ensure_current())
        with patch("app.dst.catalog.installed_build_id", return_value="200"), \
                patch("app.dst.catalog.metadata", return_value={"build_id": "200"}), \
                patch("app.dst.catalog._refresh") as refresh:
            self.assertFalse(catalog.ensure_current())
            refresh.assert_not_called()

    def test_catalog_failure_keeps_previous_file_and_exposes_error(self):
        original = '{"Master": {"groups": []}, "Caves": {"groups": []}}'
        with open(config.CATALOG_PATH, "w", encoding="utf-8") as f:
            f.write(original)
        failed = subprocess.CompletedProcess(args=[], returncode=1, stdout="bad rule", stderr="")
        with patch("app.dst.catalog.subprocess.run", return_value=failed):
            with self.assertRaises(RuntimeError):
                catalog.refresh()
        with open(config.CATALOG_PATH, encoding="utf-8") as f:
            self.assertEqual(f.read(), original)
        self.assertIn("bad rule", catalog.status()["last_error"])
        self.addCleanup(setattr, catalog, "_last_error", "")

    def test_world_rule_rejects_removed_option_value(self):
        data = {"Master": {"groups": [{"settings": [{
            "key": "autumn", "name": "秋季长度", "default": "default",
            "options": [{"value": "default"}, {"value": "longseason"}],
        }]}]}}
        with patch("app.dst.worldsettings.load_catalog", return_value=data):
            worldsettings.validate_value("Master", "autumn", "longseason")
            with self.assertRaises(ValueError):
                worldsettings.validate_value("Master", "autumn", "retired-value")

    def test_update_is_not_successful_when_catalog_refresh_fails(self):
        updater._set_job(status="running", operation="update", log=[])
        self.addCleanup(updater._set_job, status="idle", operation="update", log=[])
        child = type("Child", (), {"stdout": [], "wait": lambda self: 0})()
        with patch("app.dst.updater._ensure_steamcmd"), \
                patch("app.dst.updater._running_shards", return_value=[]), \
                patch("app.dst.updater.subprocess.Popen", return_value=child), \
                patch("app.dst.updater.installed_build_id", return_value="200"), \
                patch("app.dst.updater._refresh_settings_catalog", side_effect=updater.UpdateError("目录失败")):
            updater._update_worker("update")
        self.assertEqual(updater.get_update_status()["status"], "failed")
        self.assertIn("目录失败", updater.get_update_status()["message"])

    def test_saving_then_reverting_to_running_config_clears_pending(self):
        config.save_config({"cluster_name": "Test_A"})
        paths.ensure_cluster_skeleton("Test_A")
        activation.capture("Test_A")
        user = {"permissions": ["settings.edit"]}
        current = cluster_router.get_ini("Test_A", user)
        field = next(row for row in current["fields"] if row["key"] == "pvp")
        original = field["value"]
        changed = "false" if original == "true" else "true"

        cluster_router.put_ini(cluster_router.IniBody(cluster="Test_A", revision=current["revision"],
            values={"GAMEPLAY.pvp": changed}), user)
        self.assertEqual(activation.entries()[0]["reasons"], ["集群配置"])

        current = cluster_router.get_ini("Test_A", user)
        cluster_router.put_ini(cluster_router.IniBody(cluster="Test_A", revision=current["revision"],
            values={"GAMEPLAY.pvp": original}), user)
        self.assertEqual(activation.entries(), [])

        activation.mark("Test_A", "整档替换")
        activation.mark("Test_A", "集群配置")
        self.assertEqual(activation.entries()[0]["reasons"], ["整档替换"])

    def test_pending_restart_persists_and_only_full_startup_clears(self):
        config.save_config({"cluster_name": "Test_A"})
        paths.ensure_cluster_skeleton("Test_A")
        activation.mark("Test_A", "世界设置")
        activation.mark("Test_A", "Mod 配置")
        activation.mark("Test_A", "世界设置")
        config._config_cache = None
        rows = activation.entries()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["reasons"], ["世界设置", "Mod 配置"])

        with patch("app.dst.process.start", return_value=0), \
                patch("app.dst.process.wait_shard_ready", return_value=""), \
                patch("app.dst.process.stop"):
            process._operation_worker(["Master"], False, "start")
            self.assertEqual(len(activation.entries()), 1)
            process._operation_worker(["Master", "Caves"], False, "start")
            self.assertEqual(activation.entries(), [])

    def test_scheduled_restart_runs_once_and_skips_stopped_server(self):
        scheduler.save_schedule(True, "04:00", 5)
        now = datetime(2026, 12, 23, 4, 0, 20)
        with patch("app.dst.scheduler.process.is_running", return_value=True), \
                patch("app.dst.scheduler.process.restart_running", return_value=False), \
                patch("app.dst.scheduler.updater.is_updating", return_value=False), \
                patch("app.dst.scheduler.process.start_restart") as restart, \
                patch("app.dst.scheduler.audit.record"):
            scheduler.tick(now)
            scheduler.tick(now)
        restart.assert_called_once_with(["Master", "Caves"], save=True)

        scheduler.save_schedule(True, "05:00", 5)
        with patch("app.dst.scheduler.process.is_running", return_value=False), \
                patch("app.dst.scheduler.process.start_restart") as restart, \
                patch("app.dst.scheduler.audit.record") as record:
            scheduler.tick(datetime(2026, 12, 24, 5, 0, 10))
        restart.assert_not_called()
        self.assertIn("已跳过", record.call_args.args[1])

    def test_schedule_rejects_invalid_time(self):
        with self.assertRaises(ValueError):
            scheduler.save_schedule(True, "25:00", 5)
        with self.assertRaises(ValueError):
            scheduler.save_schedule(True, "04:00", 31)


if __name__ == "__main__":
    unittest.main()
