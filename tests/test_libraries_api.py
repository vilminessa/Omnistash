"""Медиатеки через фасад Api (Б6): права, отказы и превью фильтра.

Медиатека - сохранённый фильтр: создание/правка проверяют спецификацию тем
же компилятором, что её исполняет, удаление требует явного confirm, а
превью не пишет ничего - редактор спрашивает «что попадёт» до сохранения.
"""

import unittest

from app import repo
from app.http import scopes
from tests.test_gui import GuiCase

FILTER_YT = {"version": 1, "rules": [
    {"field": "platform", "op": "in", "values": ["youtube"]}]}


class TestLibrariesRights(unittest.TestCase):
    """Права целей: чтение - read, изменения - sources (§4)."""

    def test_scopes(self):
        for name in ("libraries_list", "library_preview"):
            self.assertEqual(scopes.scope_for(name), "read", name)
        for name in ("library_create", "library_edit", "library_delete"):
            self.assertEqual(scopes.scope_for(name), "sources", name)


class LibrariesApiCase(GuiCase):
    def setUp(self):
        super().setUp()
        self.api = self.make_api()
        self.conn = self.api.db.conn
        self.yt, _ = repo.upsert_video(self.conn, {
            "platform": "youtube", "remote_id": "vid000000001",
            "title": "Рок-клип", "channel": None})
        self.audio, _ = repo.upsert_video(self.conn, {
            "platform": "youtube", "remote_id": "vid000000002",
            "title": "Трек", "channel": None, "media_kind": "audio"})
        self.ph, _ = repo.upsert_video(self.conn, {
            "platform": "pornhub", "remote_id": "ph00000001",
            "title": "Взрослое", "channel": None})
        self.conn.execute("UPDATE videos SET status='downloaded' WHERE id=?",
                          (self.yt,))

    def test_create_list_edit_delete(self):
        made = self.api.library_create(
            {"name": "Музыка", "preset": "music", "filter": FILTER_YT})
        self.assertTrue(made.get("ok"), made)
        lid = made["id"]
        listed = self.api.libraries_list()
        self.assertTrue(listed["ok"])
        self.assertEqual([row["id"] for row in listed["libraries"]], [lid])
        self.assertEqual(listed["libraries"][0]["total"], 2)

        edited = self.api.library_edit({"id": lid, "name": "Аудио",
                                        "preset": "music", "position": 0})
        self.assertTrue(edited.get("ok"), edited)
        self.assertEqual(repo.library_get(self.conn, lid)["name"], "Аудио")

        refused = self.api.library_delete({"id": lid})
        self.assertIn("подтверждение", refused["error"])
        self.assertTrue(repo.library_get(self.conn, lid), "без confirm не удаляем")
        removed = self.api.library_delete({"id": lid, "confirm": True})
        self.assertTrue(removed.get("ok"), removed)
        self.assertIsNone(repo.library_get(self.conn, lid))
        again = self.api.library_delete({"id": lid, "confirm": True})
        self.assertIn("не найдена", again["error"])

    def test_refusals_are_text(self):
        cases = [
            ({"name": "  "}, "имя"),
            ({"name": "X", "preset": "podcasts"}, "пресет"),
            ({"name": "X", "filter": {"rules": [
                {"field": "evil", "op": "in", "values": ["x"]}]}}, "evil"),
            ({"name": "X", "filter": {"version": 9}}, "версия"),
        ]
        for request, needle in cases:
            with self.subTest(request=request):
                got = self.api.library_create(request)
                self.assertNotIn("ok", got)
                self.assertIn(needle, got["error"])
        self.api.library_create({"name": "X"})
        duplicate = self.api.library_create({"name": "X"})
        self.assertIn("уже есть", duplicate["error"])
        bad_id = self.api.library_create({"name": "Y", "preset": "mixed",
                                          "filter": None})
        self.assertTrue(bad_id.get("ok"), bad_id)
        self.assertIn("целым числом",
                      self.api.library_edit({"id": "abc", "name": "Z"})["error"])
        self.assertIn("не найдена",
                      self.api.library_edit({"id": 999, "name": "Z"})["error"])
        self.assertIn("целым числом",
                      self.api.library_delete({"id": None,
                                               "confirm": True})["error"])

    def test_preview_is_read_only_and_counts(self):
        before = self.conn.execute("SELECT COUNT(*) n FROM libraries").fetchone()["n"]
        got = self.api.library_preview({"filter": FILTER_YT})
        self.assertTrue(got["ok"], got)
        self.assertEqual(got["total"], 2)
        self.assertEqual(got["by_platform"], {"youtube": 2})
        self.assertEqual(got["by_media_type"], {"video": 1, "audio": 1})
        self.assertEqual(got["by_status"], {"known": 1, "downloaded": 1})
        self.assertEqual(len(got["samples"]), 2)
        sample = got["samples"][0]
        self.assertIn("status_label", sample)
        self.assertIn("media_label", sample)
        after = self.conn.execute("SELECT COUNT(*) n FROM libraries").fetchone()["n"]
        self.assertEqual(before, after, "превью ничего не сохраняет")

    def test_preview_refuses_bad_filter(self):
        got = self.api.library_preview({"filter": {"rules": [
            {"field": "platform", "op": "regex", "values": ["x"]}]}})
        self.assertFalse(got["ok"])
        self.assertIn("regex", got["error"])
        empty = self.api.library_preview({})
        self.assertTrue(empty["ok"], empty)
        self.assertEqual(empty["total"], 3, "пустой фильтр - все строки")

    def test_preview_samples_are_capped(self):
        for index in range(25):
            repo.upsert_video(self.conn, {
                "platform": "vk", "remote_id": f"vk{index:08d}",
                "title": f"V{index}", "channel": None})
        got = self.api.library_preview({"filter": {"rules": [
            {"field": "platform", "op": "in", "values": ["vk"]}]}})
        self.assertEqual(got["total"], 25)
        self.assertEqual(len(got["samples"]), repo.LIBRARY_SAMPLE_LIMIT)

    def test_list_videos_opens_a_library_as_scope(self):
        lid = self.api.library_create(
            {"name": "YT", "preset": "mixed", "filter": FILTER_YT})["id"]
        page = self.api.list_videos({"scope": {"type": "library", "id": lid}})
        self.assertEqual(page["total"], 2, page)
        self.assertEqual({row["title"] for row in page["rows"]},
                         {"Рок-клип", "Трек"})
        missing = self.api.list_videos({"scope": {"type": "library", "id": 999}})
        self.assertIn("не найдена", missing["error"], missing)
        self.assertEqual(missing["rows"], [])

    def test_tree_node_is_in_the_snapshot(self):
        lid = self.api.library_create(
            {"name": "YT", "preset": "mixed", "filter": FILTER_YT})["id"]
        tree = self.api.poll(0)["tree"]
        self.assertIn({"id": lid, "name": "YT", "preset": "mixed"},
                      tree["libraries"],
                      "дерево - узел навигации без COUNT на каждый poll")
        listed = self.api.libraries_list()["libraries"]
        self.assertEqual(listed[0]["total"], 2,
                         "счётчик остаётся у libraries_list (полоса чипсов)")


if __name__ == "__main__":
    unittest.main()
