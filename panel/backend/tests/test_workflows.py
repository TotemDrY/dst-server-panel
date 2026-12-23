"""Run from panel/backend with .venv/bin/python -m unittest discover -s tests."""
import os
import tempfile
import unittest
import zipfile
from unittest.mock import patch

from fastapi import HTTPException

from app import config
from app.dst import mods as mod_files, paths, saves
from app.routers import cluster, library, mods as mods_router, players, saves as saves_router, server, worldsettings


class PanelWorkflows(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = temp.name
        locations = {key: os.path.join(root, key) for key in
                     ("DATA_DIR", "BACKUP_DIR", "CONFIG_BAK_DIR", "KLEI_DIR",
                      "TEMPLATE_DIR", "CONFIG_PATH", "CATALOG_PATH", "GAME_MODS_DIR")}
        self.patch(patch.multiple(config, _config_cache=None, **locations))
        self.patch(patch("app.dst.process.is_running", return_value=False))
        self.patch(patch("app.dst.process.restart_running", return_value=False))
        config.ensure_dirs()
        config.save_config({"cluster_name": "Test_A"})
        for name in ("Test_A", "Test_B"):
            paths.ensure_cluster_skeleton(name)
        self.user = {"permissions": ["settings.edit"]}

    def patch(self, mock):
        mock.start()
        self.addCleanup(mock.stop)

    def conflict(self, fn, *args):
        with self.assertRaises(HTTPException) as caught:
            fn(*args)
        self.assertEqual(caught.exception.status_code, 409)

    def test_late_list_write_after_switch(self):
        initial = players.get_list("whitelist")
        body = players.ListBody(**{**initial, "ids": ["KU_example"]})
        cluster.activate(cluster.ActivateBody(dir="Test_B"))
        self.conflict(players.put_list, "whitelist", body)
        self.assertEqual(players.get_list("whitelist")["ids"], [])
        self.conflict(server.start, server.ShardActionBody(cluster="Test_A"))

    def test_concurrent_lists(self):
        original = players.get_list("blocklist")
        first = players.ListBody(**{**original, "ids": ["KU_first"]})
        second = players.ListBody(**{**original, "ids": ["KU_second"]})
        players.put_list("blocklist", first)
        self.conflict(players.put_list, "blocklist", second)
        self.assertEqual(players.get_list("blocklist")["ids"], ["KU_first"])

    def test_ini_revision_bound_to_directory(self):
        revision = cluster.get_ini("Test_A", self.user)["revision"]
        body = cluster.IniBody(cluster="Test_B", values={"GAMEPLAY.pvp": "true"}, revision=revision)
        self.conflict(cluster.put_ini, body)
        body.cluster = "Test_A"
        cluster.put_ini(body)
        self.conflict(cluster.put_ini, body)

    def test_world_patch_preserves_other_rules(self):
        with patch("app.dst.worldsettings.catalog_keys", return_value={"autumn", "winter"}):
            def change(key):
                original = worldsettings.get_settings("Master", "Test_A")
                body = worldsettings.UpdateBody(cluster="Test_A", shard="Master",
                    revision=original["revision"], settings={key: "longseason"})
                worldsettings.update_settings(body)
                self.conflict(worldsettings.update_settings, body)
            change("autumn")
            change("winter")
        result = worldsettings.get_settings("Master", "Test_A")
        self.assertEqual(result["overrides"], {"autumn": "longseason", "winter": "longseason"})

    def test_migration_rejects_changed_source_or_target(self):
        request = library.TransferBody(source_type="save", source_id="Test_A",
                                       target_cluster="Test_B", modules=["cluster"])
        for directory in ["Test_A", "Test_B"]:
            preview = library.preview_migration(request, self.user)
            self.assertFalse(preview["running"])
            revision = cluster.get_ini(directory, self.user)["revision"]
            cluster.put_ini(cluster.IniBody(cluster=directory, revision=revision,
                            values={"NETWORK.cluster_name": "Changed_" + directory}))
            body = library.ApplyBody(**request.model_dump(), revision=preview["revision"])
            self.conflict(library.apply_migration, body, self.user)
        body.revision = library.preview_migration(request, self.user)["revision"]
        library.apply_migration(body, self.user)
        self.assertEqual(cluster.get_ini("Test_B", self.user)["fields"][0]["value"], "Changed_Test_A")

    def test_reused_directory_does_not_inherit_archives(self):
        name = saves.create_backup("test_20261221_150000_before", "Test_B")
        saves.delete_cluster("Test_B")
        cluster.create(cluster.CreateBody(dir="Test_B", name="New world"))
        self.assertEqual(saves.list_backups("Test_B"), [])
        with self.assertRaises(saves.SaveError):
            saves.restore_backup(name, "Test_B")
        fresh = saves.create_backup("fresh", "Test_B")
        self.assertNotEqual(fresh, name)
        result = saves.delete_cluster("Test_B", delete_backups=True)
        self.assertEqual(result["deleted_backups"], 1)
        self.assertTrue(zipfile.is_zipfile(saves.backup_path(name)))

    def test_restore_and_legacy_retained_backup(self):
        name = saves.create_backup("manual", "Test_B")
        saves.restore_backup(name, "Test_B")
        self.assertEqual(len(saves.list_backups("Test_B")), 2)
        # Simulate retained backups created before the dedicated archive directory.
        os.rename(paths.resolve_cluster_dir("Test_B"), os.path.join(config.DATA_DIR, "old"))
        cluster.create(cluster.CreateBody(dir="Test_B", name="New world"))
        self.assertEqual(saves.list_backups("Test_B"), [])
        self.assertTrue(zipfile.is_zipfile(saves.backup_path(name)))

    def test_batch_enabled_states_write_once_and_validate_first(self):
        path = paths.modoverrides("Master", "Test_A")
        with open(path, "w", encoding="utf-8") as f:
            f.write('return {\n'
                    '  ["workshop-12345"] = { enabled = true, configuration_options = { speed = 2 } },\n'
                    '  ["workshop-23456"] = { enabled = true, configuration_options = {} },\n'
                    '}\n')
        body = mods_router.EnabledStatesBody(shard="Master", cluster="Test_A", states={
            "workshop-12345": False, "workshop-23456": False,
        })
        with patch("app.dst.mods._write_modoverrides", wraps=mod_files._write_modoverrides) as write:
            result = mods_router.set_enabled_states(body, self.user)
            self.assertEqual(result["changed"], 2)
            self.assertEqual(write.call_count, 1)
            body.states = {"workshop-12345": True, "missing": False}
            with self.assertRaises(HTTPException) as caught:
                mods_router.set_enabled_states(body, self.user)
            self.assertEqual(caught.exception.status_code, 400)
            self.assertEqual(write.call_count, 1)
        data = mod_files.read_modoverrides("Master", "Test_A")
        self.assertFalse(data["workshop-12345"]["enabled"])
        self.assertEqual(data["workshop-12345"]["configuration_options"], {"speed": 2})
        self.assertFalse(data["workshop-23456"]["enabled"])

    def test_create_from_retained_backup(self):
        marker = os.path.join(paths.resolve_cluster_dir("Test_A"), "Master", "save", "session", "marker")
        os.makedirs(os.path.dirname(marker))
        with open(marker, "w", encoding="utf-8") as f:
            f.write("world progress")
        backup = saves.create_backup("retained", "Test_A")
        current = next(row for row in saves_router.list_backups(all=True, user=self.user)["backups"]
                       if row["name"] == backup)
        self.assertTrue(current["cluster_exists"])
        saves.delete_cluster("Test_A")
        result = cluster.create(cluster.CreateBody(dir="Test_C", name="Recovered world", backup=backup))
        self.assertTrue(result["from_backup"])
        self.assertEqual(config.get("cluster_name"), "Test_B")
        with open(os.path.join(paths.resolve_cluster_dir("Test_C"), "Master", "save", "session", "marker"),
                  encoding="utf-8") as f:
            self.assertEqual(f.read(), "world progress")
        ini = cluster.get_ini("Test_C", self.user)
        name = next(row["value"] for row in ini["fields"] if row["key"] == "cluster_name")
        self.assertEqual(name, "Recovered world")
        self.assertTrue(zipfile.is_zipfile(saves.backup_path(backup)))
        rows = saves_router.list_backups(all=True, user=self.user)["backups"]
        recovered = next(row for row in rows if row["name"] == backup)
        self.assertTrue(recovered["archived"])
        self.assertFalse(recovered["cluster_exists"])
