"""Фильтры медиатек (Б3): компилятор app/library_filters.py.

Две половины проверки:

  * компиляция - форма спецификации, лимиты, отказы и то, что значения
    остаются bind-параметрами (SQL-инъекция - просто строка);
  * исполнение - скомпилированный фрагмент против временной базы с
    фикстурами: каждое поле/оператор обязан вернуть ожидаемые строки.
"""

import tempfile
import unittest
from pathlib import Path

from app import db as db_mod
from app import library_filters as lf


class CompileCase(unittest.TestCase):
    """Спецификация -> SQL, без базы: форма фрагмента и отказы."""

    def assert_rejected(self, spec, needle=None):
        with self.assertRaises(ValueError) as ctx:
            lf.compile_filter(spec)
        if needle is not None:
            self.assertIn(needle, str(ctx.exception))

    def test_empty_filter_is_tautology(self):
        for spec in (None, {}, {"version": 1}, {"rules": []},
                     {"version": 1, "match": "all", "rules": []}):
            with self.subTest(spec=spec):
                self.assertEqual(lf.compile_filter(spec), ("1=1", []))

    def test_values_are_bind_parameters(self):
        sql, args = lf.compile_filter({"rules": [
            {"field": "platform", "op": "in", "values": ["youtube", "vk"]}]})
        self.assertEqual(args, ["youtube", "vk"])
        self.assertEqual(sql.count("?"), 2)
        self.assertNotIn("youtube", sql, "значение не должно попасть в SQL")

    def test_rules_join_with_and(self):
        sql, _args = lf.compile_filter({"rules": [
            {"field": "platform", "op": "in", "values": ["youtube"]},
            {"field": "media_type", "op": "in", "values": ["video"]}]})
        self.assertIn(" AND ", sql)

    def test_not_wraps_rule(self):
        sql, args = lf.compile_filter({"rules": [
            {"field": "platform", "op": "in", "values": ["youtube"],
             "not": True}]})
        # Отрицание NULL-безопасное: (NOT (expr) OR (expr) IS NULL) -
        # выражение повторяется, значит, и bind-параметры тоже.
        self.assertTrue(sql.startswith("((NOT ("), sql)
        self.assertIn(") IS NULL)", sql)
        self.assertEqual(args, ["youtube", "youtube"])

    def test_unknown_field_named(self):
        self.assert_rejected({"rules": [
            {"field": "evil", "op": "in", "values": ["x"]}]}, "evil")

    def test_unknown_operator_named(self):
        self.assert_rejected({"rules": [
            {"field": "platform", "op": "regex", "values": ["x"]}]}, "regex")

    def test_operator_not_allowed_for_field(self):
        self.assert_rejected({"rules": [
            {"field": "platform", "op": "match", "values": ["x"]}]}, "platform")

    def test_bad_version(self):
        self.assert_rejected({"version": 2, "rules": []}, "2")

    def test_version_must_be_a_strict_int(self):
        # 1.0 == 1 в Python, но версия фильтра - целое из JSON: float и
        # bool отвергаем, а не принимаем молча.
        for version in (1.0, True, "1"):
            with self.subTest(version=version):
                self.assert_rejected({"version": version, "rules": []},
                                     repr(version))

    def test_only_flat_and(self):
        self.assert_rejected({"match": "any", "rules": []}, "any")

    def test_rules_must_be_list_of_objects(self):
        self.assert_rejected({"rules": "platform"}, "rules")
        self.assert_rejected({"rules": ["platform"]})

    def test_values_must_be_list(self):
        self.assert_rejected({"rules": [
            {"field": "platform", "op": "in", "values": "youtube"}]},
            "values")

    def test_arity(self):
        self.assert_rejected({"rules": [
            {"field": "platform", "op": "eq", "values": ["a", "b"]}]}, "eq")
        self.assert_rejected({"rules": [
            {"field": "rating_min", "op": "between", "values": [1]}]},
            "between")
        self.assert_rejected({"rules": [
            {"field": "platform", "op": "in", "values": []}]}, "in")

    def test_value_types(self):
        for rule in (
            {"field": "has_file", "op": "eq", "values": ["yes"]},
            {"field": "rating_min", "op": "gte", "values": ["4"]},
            {"field": "channel", "op": "in", "values": ["1"]},
            {"field": "media_type", "op": "in", "values": ["gif"]},
            {"field": "watched", "op": "eq", "values": ["maybe"]},
        ):
            with self.subTest(rule=rule):
                self.assert_rejected({"rules": [rule]}, rule["field"])

    def test_int_values_fit_sqlite_64_bit(self):
        # SQLite принимает только знаковые 64-битные целые: иначе
        # sqlite3 бросает OverflowError уже на bind, а не ValueError.
        for value in (2**64, 2**63, -(2**63) - 1):
            with self.subTest(value=value):
                self.assert_rejected({"rules": [
                    {"field": "channel", "op": "in", "values": [value]}]},
                    "channel")
        # Границы диапазона (включая -2**63) принимаются.
        for value in (2**63 - 1, -(2**63 - 1), -(2**63)):
            with self.subTest(value=value):
                lf.compile_filter({"rules": [
                    {"field": "channel", "op": "in", "values": [value]}]})

    def test_not_must_be_bool(self):
        self.assert_rejected({"rules": [
            {"field": "platform", "op": "in", "values": ["x"],
             "not": "yes"}]}, "not")

    def test_limits(self):
        rule = {"field": "platform", "op": "in", "values": ["x"]}
        self.assert_rejected({"rules": [rule] * (lf.MAX_RULES + 1)},
                             str(lf.MAX_RULES))
        self.assert_rejected({"rules": [
            {"field": "platform", "op": "in",
             "values": ["x"] * (lf.MAX_VALUES_PER_RULE + 1)}]},
            str(lf.MAX_VALUES_PER_RULE))
        self.assert_rejected({"rules": [
            {"field": "platform", "op": "in",
             "values": ["x" * (lf.MAX_STRING + 1)]}]}, str(lf.MAX_STRING))
        # Каждое правило по отдельности в лимитах, вместе - больше MAX_SPEC_BYTES.
        big = {"rules": [{"field": "platform", "op": "in",
                          "values": ["x" * 100] * 100}] * 8}
        self.assert_rejected(big, str(lf.MAX_SPEC_BYTES))

    def test_limits_allow_exactly_the_maximum(self):
        # Ровно MAX_RULES/MAX_VALUES_PER_RULE - ещё валидно (граница
        # закрыта сверху: отказ начинается с +1, см. test_limits).
        rule = {"field": "platform", "op": "in", "values": ["x"]}
        lf.compile_filter({"rules": [rule] * lf.MAX_RULES})
        lf.compile_filter({"rules": [
            {"field": "platform", "op": "in",
             "values": ["x"] * lf.MAX_VALUES_PER_RULE}]})


class FilterCase(unittest.TestCase):
    """Скомпилированный фильтр против временной базы с фикстурами."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        database = db_mod.Database(Path(self._tmp.name) / "lib.db")
        self.addCleanup(database.close)
        self.conn = database.conn
        self._seed()

    def _video(self, key, platform, *, media="video", status="known",
               channel=None, tags=None, rating=None, watched=None,
               uploaded=None, added="2024-01-01T00:00:00",
               title="Без названия"):
        cur = self.conn.execute(
            """INSERT INTO videos (key, platform, remote_id, channel_id, title,
                                   media_kind, status, user_tags, user_rating,
                                   watched_at, uploaded_at, first_seen_at,
                                   updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (key, platform, key.split(":", 1)[1], channel, title, media,
             status, tags, rating, watched, uploaded, added, "t"))
        return int(cur.lastrowid)

    def _seed(self):
        conn = self.conn
        for sid in ("A", "B"):
            conn.execute(
                "INSERT INTO storages (id, path, label, created_at, updated_at) "
                "VALUES (?,?,?,?,?)",
                (sid, rf"D:\lib{sid}", sid, "t", "t"))
        conn.execute(
            "INSERT INTO channels (platform, remote_id, title, created_at, "
            "updated_at) VALUES ('youtube','UC1','Канал один','t','t')")
        conn.execute(
            "INSERT INTO channels (platform, remote_id, title, created_at, "
            "updated_at) VALUES ('vk','UC2','Канал два','t','t')")
        self.v1 = self._video(
            "youtube:v1", "youtube", status="downloaded", channel=1,
            tags="рок, живой", rating=4, watched="2024-05-01T00:00:00",
            uploaded="2024-01-15", added="2024-02-01T00:00:00",
            title="Альфа клип")
        self.v2 = self._video(
            "youtube:v2", "youtube", media="audio", channel=1,
            uploaded="2023-06-01", added="2024-03-01T00:00:00",
            title="Бета трек")
        self.v3 = self._video(
            "vk:v3", "vk", status="downloaded", channel=2, tags="джаз",
            rating=5, added="2023-01-10T00:00:00", title="Гамма клип")
        self.v4 = self._video(
            "local:v4", "local", media="audio", status="missing",
            tags="рок-н-ролл", rating=0, watched="2024-06-01T00:00:00",
            uploaded="2022-01-01", added="2022-12-31T00:00:00",
            title="Дельта аудио")
        # Файлы: у v4 файл есть в индексе, но помечен missing.
        for video, path, storage, missing in (
                (self.v1, r"D:\libA\1.mp4", "A", 0),
                (self.v3, r"D:\libB\3.mp4", "B", 0),
                (self.v4, r"D:\libB\4.mp4", "B", 1)):
            conn.execute(
                "INSERT INTO files (video_id, kind, path, size, storage_id, "
                "missing) VALUES (?,?,?,?,?,?)",
                (video, "video", path, 100, storage, missing))
        conn.execute(
            "INSERT INTO tags (platform, slug, name) "
            "VALUES ('youtube','music','Музыка')")
        conn.execute(
            "INSERT INTO tags (platform, slug, name) VALUES ('vk','jazz','Джаз')")
        conn.execute("INSERT INTO video_tags (video_id, tag_id) VALUES (?,1)",
                     (self.v1,))
        conn.execute("INSERT INTO video_tags (video_id, tag_id) VALUES (?,2)",
                     (self.v3,))
        conn.execute(
            "INSERT INTO playlists (platform, remote_id, title, created_at, "
            "updated_at) VALUES ('youtube','PL1','Плейлист','t','t')")
        conn.execute(
            "INSERT INTO playlist_items (playlist_id, video_id, position, "
            "added_at) VALUES (1,?,1,'t')", (self.v2,))
        # Удалённая позиция: vid3 исторически был в плейлисте, но уже нет.
        conn.execute(
            "INSERT INTO playlist_items (playlist_id, video_id, position, "
            "added_at, removed_at) VALUES (1,?,2,'t','t')", (self.v3,))
        conn.execute(
            "INSERT INTO collections (name, created_at) "
            "VALUES ('Избранное','t')")
        conn.execute(
            "INSERT INTO collection_items (collection_id, video_id, position, "
            "added_at) VALUES (1,?,0,'t')", (self.v1,))

    def rule(self, field, op, *values, not_=False):
        rule = {"field": field, "op": op, "values": list(values)}
        if not_:
            rule["not"] = True
        return {"version": 1, "match": "all", "rules": [rule]}

    def ids(self, spec):
        sql, args = lf.compile_filter(spec)
        rows = self.conn.execute(
            f"SELECT v.id FROM videos v WHERE {sql} ORDER BY v.id", args)
        return [row["id"] for row in rows]

    def test_empty_filter_matches_everything(self):
        self.assertEqual(self.ids(None), [1, 2, 3, 4])
        self.assertEqual(self.ids({"version": 1, "rules": []}), [1, 2, 3, 4])

    def test_media_type(self):
        self.assertEqual(self.ids(self.rule("media_type", "in", "video")),
                         [1, 3])
        self.assertEqual(
            self.ids(self.rule("media_type", "not_in", "video")), [2, 4])
        self.assertEqual(
            self.ids(self.rule("media_type", "in", "audio", "image")), [2, 4])

    def test_platform(self):
        self.assertEqual(self.ids(self.rule("platform", "in", "youtube")),
                         [1, 2])
        self.assertEqual(self.ids(self.rule("platform", "eq", "vk")), [3])
        self.assertEqual(
            self.ids(self.rule("platform", "not_in", "youtube")), [3, 4])
        # ИЛИ внутри values одного правила.
        self.assertEqual(
            self.ids(self.rule("platform", "in", "vk", "local")), [3, 4])

    def test_storage(self):
        self.assertEqual(self.ids(self.rule("storage", "in", "A")), [1])
        # missing=1 - файла фактически нет, хранилище не считается.
        self.assertEqual(self.ids(self.rule("storage", "in", "B")), [3])
        self.assertEqual(self.ids(self.rule("storage", "not_in", "A")),
                         [2, 3, 4])

    def test_status(self):
        self.assertEqual(self.ids(self.rule("status", "in", "downloaded")),
                         [1, 3])
        self.assertEqual(self.ids(self.rule("status", "eq", "known")), [2])
        self.assertEqual(self.ids(self.rule("status", "in", "missing")), [4])

    def test_has_file(self):
        self.assertEqual(self.ids(self.rule("has_file", "eq", True)), [1, 3])
        self.assertEqual(self.ids(self.rule("has_file", "eq", False)), [2, 4])

    def test_watched(self):
        self.assertEqual(self.ids(self.rule("watched", "eq", "yes")), [1, 4])
        self.assertEqual(self.ids(self.rule("watched", "eq", "no")), [2, 3])
        self.assertEqual(self.ids(self.rule("watched", "eq", "any")),
                         [1, 2, 3, 4])

    def test_rating_min(self):
        self.assertEqual(self.ids(self.rule("rating_min", "gte", 4)), [1, 3])
        # NULL рейтинг - как 0 (COALESCE), как в list_videos.
        self.assertEqual(self.ids(self.rule("rating_min", "lte", 0)), [2, 4])
        self.assertEqual(self.ids(self.rule("rating_min", "between", 4, 5)),
                         [1, 3])
        self.assertEqual(self.ids(self.rule("rating_min", "eq", 5)), [3])

    def test_user_tag_is_token_match(self):
        self.assertEqual(self.ids(self.rule("user_tag", "contains", "рок")),
                         [1])
        # регистр не важен (nlow)...
        self.assertEqual(self.ids(self.rule("user_tag", "contains", "ЖИВОЙ")),
                         [1])
        # ...а «рок-н-ролл» - не тег «рок»: совпадение токена, не подстроки.
        self.assertEqual(self.ids(self.rule("user_tag", "contains", "н-ролл")),
                         [])
        self.assertEqual(
            self.ids(self.rule("user_tag", "contains", "джаз", "рок")), [1, 3])

    def test_platform_tag(self):
        self.assertEqual(self.ids(self.rule("platform_tag", "in", "music")),
                         [1])
        self.assertEqual(
            self.ids(self.rule("platform_tag", "in", "jazz", "music")), [1, 3])
        self.assertEqual(
            self.ids(self.rule("platform_tag", "not_in", "music")), [2, 3, 4])

    def test_channel(self):
        self.assertEqual(self.ids(self.rule("channel", "in", 1)), [1, 2])
        self.assertEqual(self.ids(self.rule("channel", "eq", 2)), [3])
        self.assertEqual(self.ids(self.rule("channel", "not_in", 1)), [3, 4])

    def test_not_in_equals_in_with_not_for_channel(self):
        # NULL-безопасное отрицание: «не in» и in+not дают одинаковое
        # множество - включая v4, у которого канала нет (channel_id NULL).
        self.assertEqual(
            self.ids(self.rule("channel", "not_in", 1)),
            self.ids(self.rule("channel", "in", 1, not_=True)))
        self.assertEqual(self.ids(self.rule("channel", "in", 1, not_=True)),
                         [3, 4])

    def test_playlist_uses_current_membership(self):
        # vid3 лежит в плейлисте с removed_at - он уже не «в плейлисте».
        self.assertEqual(self.ids(self.rule("playlist", "in", 1)), [2])
        self.assertEqual(self.ids(self.rule("playlist", "not_in", 1)),
                         [1, 3, 4])

    def test_collection(self):
        self.assertEqual(self.ids(self.rule("collection", "in", 1)), [1])
        self.assertEqual(self.ids(self.rule("collection", "not_in", 1)),
                         [2, 3, 4])

    def test_query_uses_fts(self):
        self.assertEqual(self.ids(self.rule("query", "match", "клип")), [1, 3])
        self.assertEqual(self.ids(self.rule("query", "match", "трек")), [2])

    def test_uploaded_and_added_dates(self):
        self.assertEqual(
            self.ids(self.rule("uploaded_from", "gte", "2024-01-01")), [1])
        self.assertEqual(
            self.ids(self.rule("uploaded_to", "lte", "2023-12-31")), [2, 4])
        self.assertEqual(
            self.ids(self.rule("uploaded_from", "eq", "2024-01-15")), [1])
        # eq - именно равенство, а не «от даты»: 1 января ничего не отсекает.
        self.assertEqual(
            self.ids(self.rule("uploaded_from", "eq", "2024-01-01")), [])
        self.assertEqual(
            self.ids(self.rule("added_to", "eq", "2022-12-31T00:00:00")), [4])
        self.assertEqual(
            self.ids(self.rule("added_from", "gte", "2024-01-01")), [1, 2])
        self.assertEqual(
            self.ids(self.rule("added_to", "lte", "2023-12-31")), [3, 4])

    def test_not_is_null_safe_for_dates(self):
        # v3 без uploaded_at: отрицание «>= дата» включает и его - NOT
        # (NULL) выпал бы из WHERE, а строка без значения не должна
        # молча пропадать из «не ...».
        self.assertEqual(
            self.ids(self.rule("uploaded_from", "gte", "2024-01-01",
                               not_=True)), [2, 3, 4])
        # Для дат без NULL отрицание - ровно дополнение положительного.
        self.assertEqual(
            self.ids(self.rule("added_from", "gte", "2024-01-01", not_=True)),
            [3, 4])

    def test_not_inverts_rule(self):
        self.assertEqual(
            self.ids(self.rule("platform", "in", "youtube", not_=True)),
            [3, 4])
        self.assertEqual(
            self.ids(self.rule("has_file", "eq", True, not_=True)), [2, 4])

    def test_rules_are_anded(self):
        spec = {"version": 1, "rules": [
            {"field": "platform", "op": "in", "values": ["youtube"]},
            {"field": "media_type", "op": "in", "values": ["video"]}]}
        self.assertEqual(self.ids(spec), [1])

    def test_sql_injection_is_just_a_value(self):
        evil = "youtube'; DROP TABLE videos; --"
        self.assertEqual(self.ids(self.rule("platform", "in", evil)), [])
        self.assertEqual(self.ids(self.rule("user_tag", "contains", evil)), [])
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) n FROM videos").fetchone()["n"], 4,
            "таблица videos не должна пострадать")

    def test_fts_injection_stays_inside_match(self):
        # Кавычки/операторы FTS экранируются repo.fts_query: запрос не
        # ломается и не превращается в «найти всё».
        self.assertEqual(
            self.ids(self.rule("query", "match", 'клип" OR 1=1 --')), [])

    def test_query_of_punctuation_matches_nothing(self):
        # Честно о поведении (оно историческое): одни знаки препинания -
        # это валидная FTS-фраза без токенов, она ничего не находит.
        # Не ошибка и не «найти всё»: тавтология 1=1 - только для пустого
        # запроса, а пустой/пробельный отвергает проверка _check_text.
        self.assertEqual(self.ids(self.rule("query", "match", "!!! -- ...")),
                         [])


if __name__ == "__main__":
    unittest.main()
