"""Чистая логика субтитров: форматы, нормализация, имена дорожек, ключ кэша."""

import hashlib
import json
import sqlite3
import unittest

from app import subtitles as subs


class TestDecode(unittest.TestCase):
    def test_utf8_with_bom(self):
        text, encoding = subs.decode_bytes(b"\xef\xbb\xbfWEBVTT\n")
        self.assertEqual(text, "WEBVTT\n")
        self.assertEqual(encoding, "utf-8-sig")

    def test_utf8_without_bom(self):
        text, encoding = subs.decode_bytes("привет".encode("utf-8"))
        self.assertEqual(text, "привет")
        self.assertEqual(encoding, "utf-8")

    def test_cp1251(self):
        text, encoding = subs.decode_bytes("Привет, мир".encode("cp1251"))
        self.assertEqual(text, "Привет, мир")
        self.assertEqual(encoding, "cp1251")

    def test_undefined_byte_is_replaced_honestly(self):
        # 0x98 нет в cp1251: честное имя - с заменой, а не «cp1251».
        text, encoding = subs.decode_bytes(b"ok\x98")
        self.assertEqual(encoding, "cp1251-replace")
        self.assertTrue(text.startswith("ok"))
        self.assertIn("\ufffd", text)

    def test_empty(self):
        self.assertEqual(subs.decode_bytes(b""), ("", "utf-8"))


VTT_SAMPLE = (
    "\ufeffWEBVTT\r\nKind: captions\r\n\r\n"
    "NOTE это комментарий\r\nещё строка\r\n\r\n"
    "STYLE\r\n::cue { color: red }\r\n\r\n"
    "REGION\r\nid:r1 width:40%\r\n\r\n"
    "intro\r\n00:00:01.000 --> 00:00:03.500 align:start position:10%\r\n"
    "Привет\r\nмир\r\n\r\n"
    "00:04.000 --> 00:05.250\r\nКороткая запись\r\n"
)


class TestParseVtt(unittest.TestCase):
    def test_settings_notes_and_multiline(self):
        cues = subs.parse_vtt(VTT_SAMPLE)
        self.assertEqual(len(cues), 2)
        self.assertEqual(cues[0], {"start": 1.0, "end": 3.5, "text": "Привет\nмир"})
        self.assertEqual(cues[1], {"start": 4.0, "end": 5.25, "text": "Короткая запись"})

    def test_empty_and_broken_blocks(self):
        text = ("WEBVTT\n\n"
                "00:00:01.000 --> не время\nтекст\n\n"
                "просто текст без таймкода\n\n"
                "00:00:02.000 --> 00:00:03.000\n\n"
                "00:00:05.000 --> 00:00:06.000\nок\n")
        cues = subs.parse_vtt(text)
        # пустой cue парсер сохраняет (его уберёт normalize_cues), битые - нет
        self.assertEqual([cue["text"] for cue in cues], ["", "ок"])

    def test_empty_text(self):
        self.assertEqual(subs.parse_vtt(""), [])

    def test_header_without_blank_line(self):
        cues = subs.parse_vtt("WEBVTT\n00:00:01.000 --> 00:00:02.000\nок\n")
        self.assertEqual(len(cues), 1)
        self.assertEqual(cues[0]["text"], "ок")


SRT_SAMPLE = (
    "\ufeff1\r\n"
    "00:00:01,000 --> 00:00:04,000\r\n"
    "Первый\r\nмногострочный\r\n\r\n"
    "\r\n"
    "00:00:05,500 --> 00:00:07,000\r\n"
    "Без индекса\r\n\r\n"
    "битый блок\r\n"
)


class TestParseSrt(unittest.TestCase):
    def test_multiline_and_missing_index(self):
        cues = subs.parse_srt(SRT_SAMPLE)
        self.assertEqual(len(cues), 2)
        self.assertEqual(cues[0]["text"], "Первый\nмногострочный")
        self.assertEqual(cues[1]["start"], 5.5)
        self.assertEqual(cues[1]["text"], "Без индекса")

    def test_auto_understands_both(self):
        self.assertEqual(subs.parse_subtitles(VTT_SAMPLE), subs.parse_vtt(VTT_SAMPLE))
        self.assertEqual(subs.parse_subtitles(SRT_SAMPLE), subs.parse_srt(SRT_SAMPLE))

    def test_unknown_format_is_called_out(self):
        with self.assertRaises(ValueError):
            subs.parse_bytes(b"WEBVTT\n", "vvt")


class TestBuild(unittest.TestCase):
    def test_timestamps(self):
        self.assertEqual(subs.format_timestamp_vtt(3661.234), "01:01:01.234")
        self.assertEqual(subs.format_timestamp_srt(3661.234), "01:01:01,234")
        self.assertEqual(subs.format_timestamp_vtt(0), "00:00:00.000")
        self.assertEqual(subs.format_timestamp_vtt(None), "00:00:00.000")
        self.assertEqual(subs.format_timestamp_vtt(-5), "00:00:00.000")
        self.assertEqual(subs.format_timestamp_vtt(360000), "100:00:00.000")

    def test_vtt_header_and_skips(self):
        text = subs.build_vtt([
            {"start": 0, "end": 1, "text": "раз"},
            {"start": 1, "end": 2, "text": "  "},
            {"start": 3, "end": 3, "text": "нулевая"},
        ])
        self.assertTrue(text.startswith("WEBVTT\n\n"))
        self.assertIn("00:00:00.000 --> 00:00:01.000\nраз\n", text)
        self.assertEqual(text.count("-->"), 1)

    def test_srt_numbers_cues(self):
        text = subs.build_srt([
            {"start": 0, "end": 1, "text": "раз"},
            {"start": 1, "end": 2, "text": "два"},
        ])
        self.assertTrue(text.startswith(
            "1\n00:00:00,000 --> 00:00:01,000\nраз\n\n2\n00:00:01,000 --> 00:00:02,000\nдва\n"))

    def test_blank_lines_inside_text_are_collapsed(self):
        # Пустая строка внутри cue разорвала бы блок при обратном разборе.
        text = subs.build_vtt([{"start": 0, "end": 1, "text": "a\n\nb  \n"}])
        self.assertIn("a\nb\n", text)
        self.assertEqual(subs.parse_vtt(text)[0]["text"], "a\nb")


class TestRoundtrip(unittest.TestCase):
    CUES = [
        {"start": 1.0, "end": 3.5, "text": "Привет\nмир"},
        {"start": 4.001, "end": 5.25, "text": "One line"},
    ]

    def test_vtt(self):
        self.assertEqual(subs.parse_vtt(subs.build_vtt(self.CUES)), self.CUES)

    def test_srt(self):
        self.assertEqual(subs.parse_srt(subs.build_srt(self.CUES)), self.CUES)


class TestWrap(unittest.TestCase):
    def test_short_text_stays(self):
        self.assertEqual(subs.wrap_text("коротко"), "коротко")
        self.assertEqual(subs.wrap_text(""), "")

    def test_prefers_sentence_end(self):
        text = "Первое предложение закончилось. И началось второе, которое длинное."
        self.assertEqual(
            subs.wrap_text(text),
            "Первое предложение закончилось.\nИ началось второе, которое длинное.")

    def test_prefers_conjunction(self):
        text = "один два три четыре пять и шесть семь восемь девять"
        out = subs.wrap_text(text)
        self.assertIn("\nи ", out)
        for line in out.splitlines():
            self.assertLessEqual(len(line), subs.MAX_LINE)

    def test_lines_fit_limit(self):
        text = "слово " * 8
        out = subs.wrap_text(text.strip(), max_line=20)
        for line in out.splitlines():
            self.assertLessEqual(len(line), 20)

    def test_never_loses_words(self):
        text = " ".join(["слово"] * 40)
        out = subs.wrap_text(text)
        self.assertGreater(len(out.splitlines()), 2)   # не влез - строк больше
        self.assertEqual(" ".join(out.split()), " ".join(text.split()))


class TestNormalize(unittest.TestCase):
    def test_overlap_is_trimmed(self):
        out = subs.normalize_cues([
            {"start": 0, "end": 5, "text": "первый"},
            {"start": 3, "end": 7, "text": "второй"},
        ])
        self.assertEqual([(c["start"], c["end"]) for c in out], [(0, 5), (5, 7)])

    def test_min_gap(self):
        out = subs.normalize_cues([
            {"start": 0, "end": 5, "text": "первый"},
            {"start": 3, "end": 9, "text": "второй"},
        ], min_gap=0.5)
        self.assertEqual(out[1]["start"], 5.5)

    def test_broken_and_empty_are_dropped(self):
        out = subs.normalize_cues([
            {"start": 5, "end": 5, "text": "нулевой"},
            {"start": 7, "end": 6, "text": "обратный"},
            {"start": "мусор", "end": 8, "text": "битый"},
            {"start": 0, "end": 1, "text": "  "},
            {"start": 0, "end": 1, "text": "живой"},
        ])
        self.assertEqual([c["text"] for c in out], ["живой"])

    def test_huge_cue_is_capped(self):
        out = subs.normalize_cues([{"start": 10, "end": 100, "text": "долгий"}])
        self.assertEqual(out[0]["end"], 17.0)   # 10 + MAX_DURATION

    def test_unsorted_input_is_sorted(self):
        out = subs.normalize_cues([
            {"start": 9, "end": 10, "text": "второй"},
            {"start": 1, "end": 2, "text": "первый"},
        ])
        self.assertEqual([c["text"] for c in out], ["первый", "второй"])

    def test_swallowed_by_overlap_is_dropped(self):
        out = subs.normalize_cues([
            {"start": 0, "end": 10, "text": "длинный"},
            {"start": 1, "end": 2, "text": "короткий"},
        ])
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["text"], "длинный")

    def test_long_line_is_wrapped(self):
        out = subs.normalize_cues([{
            "start": 0, "end": 5,
            "text": "Это очень длинная строка субтитра, которую надо разбить на две строки."
        }])
        lines = out[0]["text"].splitlines()
        self.assertEqual(len(lines), 2)
        for line in lines:
            self.assertLessEqual(len(line), subs.MAX_LINE)


class TestCpsHints(unittest.TestCase):
    def test_cps(self):
        self.assertEqual(subs.cue_cps({"start": 1, "end": 3, "text": "1234567890"}), 5.0)

    def test_cps_ignores_line_breaks(self):
        cue = {"start": 0, "end": 2, "text": "12345\n67890"}
        self.assertEqual(subs.cue_cps(cue), 5.0)

    def test_zero_duration(self):
        self.assertEqual(subs.cue_cps({"start": 2, "end": 2, "text": "x"}), 0.0)

    def test_hints(self):
        slow = {"start": 0, "end": 10, "text": "десять символов"}
        fast = {"start": 0, "end": 1, "text": "очень быстро и много букв"}
        found = subs.hints([slow, fast], max_cps=20)
        self.assertEqual([h["index"] for h in found], [1])
        self.assertEqual(found[0]["kind"], "cps")

    def test_hints_lines_overflow(self):
        found = subs.hints([{"start": 0, "end": 5, "text": "a\nb\nc"}])
        self.assertEqual(found[0]["kind"], "lines")


class TestNames(unittest.TestCase):
    def test_parse_asr(self):
        parsed = subs.parse_name("movie.ru.asr.v3.vtt")
        self.assertEqual(parsed["video"], "movie")
        self.assertEqual(parsed["kind"], "asr")
        self.assertEqual(parsed["origin"], "asr")
        self.assertEqual(parsed["lang"], "ru")
        self.assertIsNone(parsed["source_lang"])
        self.assertEqual(parsed["version"], 3)

    def test_parse_path_and_dots_in_stem(self):
        parsed = subs.parse_name(r"C:\video\my.movie.2024.en-US.asr.v12.vtt")
        self.assertEqual(parsed["video"], "my.movie.2024")
        self.assertEqual(parsed["lang"], "en-us")
        self.assertEqual(parsed["version"], 12)

    def test_parse_mt(self):
        parsed = subs.parse_name("movie.en-ru.mt.v2.vtt")
        self.assertEqual(parsed["kind"], "mt")
        self.assertEqual(parsed["origin"], "mt")
        self.assertEqual(parsed["source_lang"], "en")
        self.assertEqual(parsed["lang"], "ru")

    def test_parse_mt_with_script(self):
        parsed = subs.parse_name("movie.zh-Hans-en.mt.v1.vtt")
        self.assertEqual((parsed["source_lang"], parsed["lang"]), ("zh-hans", "en"))
        parsed = subs.parse_name("movie.en-zh-Hans.mt.v1.vtt")
        self.assertEqual((parsed["source_lang"], parsed["lang"]), ("en", "zh-hans"))

    def test_garbage_is_none(self):
        for name in ("", None, "movie.asr.v1.vtt", "movie.ru.asr.vX.vtt",
                     "movie.ru.xx.v1.vtt", "movie.ru.asr.v1.mp4",
                     "movie.ru.asr.v1.vtt.extra", "movie.ru.asr.v0.vtt",
                     "movie.он.asr.v1.vtt", "movie.ru.asr.v12345.vtt",
                     "movie.ru.mt.v1.vtt"):
            self.assertIsNone(subs.parse_name(name), name)

    def test_build_and_parse_roundtrip(self):
        for name in (subs.build_name("movie", "asr", "ru", 2),
                     subs.build_name("movie", "mt", "en", 5, source_lang="ru")):
            parsed = subs.parse_name(name)
            self.assertIsNotNone(parsed)
            self.assertEqual(
                subs.build_name(parsed["video"], parsed["kind"], parsed["lang"],
                                parsed["version"], parsed["source_lang"]),
                name)

    def test_build_rejects_garbage(self):
        for args, kwargs in (
            (("", "asr", "ru", 1), {}),
            (("movie", "asr", "р у", 1), {}),
            (("movie", "xx", "ru", 1), {}),
            (("movie", "asr", "ru", 0), {}),
            (("movie", "mt", "ru", 1), {}),                    # нет source_lang
            (("../evil", "asr", "ru", 1), {}),
        ):
            with self.assertRaises(ValueError, msg=repr(args)):
                subs.build_name(*args, **kwargs)

    def test_next_version(self):
        names = ["m.ru.asr.v1.vtt", "m.ru.asr.v3.vtt", "m.RU.asr.v5.vtt",
                 "m.en.asr.v9.vtt", "m.en-ru.mt.v1.vtt", "m.en-ru.mt.v4.vtt",
                 "мусор.vtt"]
        self.assertEqual(subs.next_version(names, "m", "asr", "ru"), 6)
        self.assertEqual(subs.next_version(names, "m", "asr", "en"), 10)
        self.assertEqual(subs.next_version(names, "m", "mt", "ru"), 5)
        self.assertEqual(subs.next_version(names, "m", "asr", "ja"), 1)
        self.assertEqual(subs.next_version(names, "other", "asr", "ru"), 1)

    def test_next_version_rejects_bad_lang(self):
        with self.assertRaises(ValueError):
            subs.next_version([], "m", "asr", "р у")


class TestTracksOf(unittest.TestCase):
    def test_format_json_wins_name_fallback(self):
        files = [
            {"id": 11, "kind": "subtitle", "path": "video.ru.asr.v1.vtt",
             "format_json": json.dumps({"origin": "asr", "lang": "ru", "version": 2,
                                        "engine": "faster-whisper"})},
            {"id": 12, "kind": "subtitle", "path": "video.en-ru.mt.v3.vtt",
             "format_json": "{битый json"},
            {"id": 13, "kind": "video", "path": "video.mp4", "format_json": None},
            {"id": 14, "kind": "subtitle", "path": "без схемы.vtt", "format_json": None},
        ]
        tracks = subs.tracks_of(files)
        self.assertEqual([t["file_id"] for t in tracks], [11, 12])
        self.assertEqual(tracks[0]["version"], 2)          # format_json главнее
        self.assertEqual(tracks[0]["engine"], "faster-whisper")
        self.assertEqual(tracks[1]["origin"], "mt")
        self.assertEqual(tracks[1]["source_lang"], "en")
        self.assertEqual(tracks[1]["version"], 3)          # fallback на имя
        self.assertIsNone(tracks[1]["engine"])

    def test_bad_format_json_values_fall_back_to_name(self):
        files = [{"id": 1, "kind": "subtitle", "path": "v.ru.asr.v4.vtt",
                  "format_json": json.dumps({"lang": "р у", "origin": "xx",
                                             "version": 0})}]
        track = subs.tracks_of(files)[0]
        self.assertEqual((track["lang"], track["origin"], track["version"]),
                         ("ru", "asr", 4))

    def test_strings_and_sorting(self):
        tracks = subs.tracks_of(["b.ru.asr.v1.vtt", "a.en.asr.v2.vtt", "note.txt"])
        self.assertEqual([(t["lang"], t["path"]) for t in tracks],
                         [("en", "a.en.asr.v2.vtt"), ("ru", "b.ru.asr.v1.vtt")])

    def test_sqlite_row(self):
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row     # как в repo.Database
        try:
            conn.execute("CREATE TABLE files(id INTEGER, kind TEXT, path TEXT, format_json TEXT)")
            conn.execute("INSERT INTO files VALUES(7, 'subtitle', 'v.ru.asr.v1.vtt', ?)",
                         (json.dumps({"lang": "ru", "origin": "asr", "version": 5}),))
            row = conn.execute("SELECT id, kind, path, format_json FROM files").fetchone()
            tracks = subs.tracks_of([row])
        finally:
            conn.close()
        self.assertEqual(tracks[0]["file_id"], 7)
        self.assertEqual(tracks[0]["version"], 5)
        self.assertEqual(tracks[0]["lang"], "ru")

    def test_empty(self):
        self.assertEqual(subs.tracks_of([]), [])
        self.assertEqual(subs.tracks_of(None), [])


class TestCacheKey(unittest.TestCase):
    def test_deterministic(self):
        first = subs.cache_key("abc", "asr", "ru", source_lang="en",
                               engine="faster-whisper", engine_version="1.0",
                               settings_hash="s1")
        second = subs.cache_key("abc", "asr", "ru", source_lang="en",
                                engine="faster-whisper", engine_version="1.0",
                                settings_hash="s1")
        self.assertEqual(first, second)
        self.assertEqual(len(first), 64)

    def test_every_field_matters(self):
        base = {"source_hash": "abc", "kind": "asr", "lang": "ru"}
        keys = {subs.cache_key(**base)}
        for name, value in (("source_hash", "abd"), ("kind", "mt"), ("lang", "en"),
                            ("source_lang", "en"), ("engine", "x"),
                            ("engine_version", "2"), ("settings_hash", "s")):
            keys.add(subs.cache_key(**{**base, name: value}))
        self.assertEqual(len(keys), 8)

    def test_case_and_none_are_normalized(self):
        self.assertEqual(
            subs.cache_key("abc", "ASR", "RU", source_lang="EN"),
            subs.cache_key("abc", "asr", "ru", source_lang="en"))
        self.assertEqual(
            subs.cache_key("abc", "asr", "ru"),
            subs.cache_key("abc", "asr", "ru", engine=None,
                           engine_version="", settings_hash=None))

    def test_payload_is_structural_json(self):
        payload = subs.cache_payload("abc", "asr", "ru")
        self.assertEqual(list(payload), list(subs.CACHE_FIELDS))
        data = json.dumps(payload, sort_keys=True, separators=(",", ":"),
                          ensure_ascii=False)
        self.assertEqual(subs.cache_key("abc", "asr", "ru"),
                         hashlib.sha256(data.encode("utf-8")).hexdigest())


class TestParseBytes(unittest.TestCase):
    def test_cp1251_srt(self):
        raw = "1\r\n00:00:01,000 --> 00:00:02,000\r\nПривет\r\n".encode("cp1251")
        cues, encoding = subs.parse_bytes(raw, "srt")
        self.assertEqual(encoding, "cp1251")
        self.assertEqual(cues[0]["text"], "Привет")

    def test_utf8_bom_vtt(self):
        raw = "\ufeffWEBVTT\n\n00:00:01.000 --> 00:00:02.000\nок\n".encode("utf-8")
        cues, encoding = subs.parse_bytes(raw, "vtt")
        self.assertEqual(encoding, "utf-8-sig")
        self.assertEqual(cues[0]["text"], "ок")


if __name__ == "__main__":
    unittest.main()
