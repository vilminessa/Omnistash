"""Нормализация метаданных: ключи, даты, разбор ссылок, «худой» raw_json."""

import json
import unittest

from app.metadata import (classify_url, flat_entry, normalize_video,
                          playlist_kind, slim_info, video_key)
from app.util import human_size, iso_date, sanitize_name


class TestIsoDate(unittest.TestCase):
    def test_yyyymmdd(self):
        self.assertEqual(iso_date("20250101"), "2025-01-01")

    def test_iso_with_time(self):
        self.assertEqual(iso_date("2025-01-01T12:00:00Z"), "2025-01-01")

    def test_garbage_is_none(self):
        # Мусор не должен превращаться в «0001-01-01» и ломать сортировку.
        self.assertIsNone(iso_date("вчера"))
        self.assertIsNone(iso_date(""))
        self.assertIsNone(iso_date(None))
        self.assertIsNone(iso_date("2025-13-45"))


class TestClassifyUrl(unittest.TestCase):
    LIST = "PLrAXtmRdnEQy6nuLMOV8u4-y_q0Q_hG7x"

    def test_watch_is_video(self):
        info = classify_url("https://www.youtube.com/watch?v=dQw4w9WgXcQ")
        self.assertEqual(info["kind"], "video")
        self.assertEqual(info["video_id"], "dQw4w9WgXcQ")

    def test_watch_with_list_is_playlist(self):
        # Так ссылки и вставляют: watch?v=...&list=... - имеется в виду список.
        info = classify_url(
            f"https://www.youtube.com/watch?v=dQw4w9WgXcQ&list={self.LIST}")
        self.assertEqual(info["kind"], "playlist")
        self.assertEqual(info["playlist_id"], self.LIST)
        self.assertEqual(info["video_id"], "dQw4w9WgXcQ")

    def test_playlist_url(self):
        info = classify_url(f"https://www.youtube.com/playlist?list={self.LIST}")
        self.assertEqual(info["kind"], "playlist")

    def test_short_link(self):
        info = classify_url("https://youtu.be/dQw4w9WgXcQ?t=42")
        self.assertEqual(info["kind"], "video")

    def test_handle_channel(self):
        info = classify_url("https://www.youtube.com/@SomeChannel/videos")
        self.assertEqual(info["kind"], "channel")
        self.assertEqual(info["handle"], "SomeChannel")

    def test_channel_id(self):
        info = classify_url("https://www.youtube.com/channel/UCuAXFkgsw1L7xaCfnd5JJOw")
        self.assertEqual(info["kind"], "channel")
        self.assertEqual(info["channel_id"], "UCuAXFkgsw1L7xaCfnd5JJOw")

    def test_channel_with_uploads_playlist(self):
        # Загрузки канала - playlist UU...: подписываем источник как «канал».
        info = classify_url(
            "https://www.youtube.com/playlist?list=UUuAXFkgsw1L7xaCfnd5JJOw")
        self.assertEqual(info["kind"], "playlist")

    def test_garbage(self):
        self.assertEqual(classify_url("просто текст")["kind"], "unknown")

    def test_foreign_host_is_not_youtube(self):
        # Чужой хост не получает youtube-платформу и youtube-правила: именно
        # на это опираются прямые вызовы sources.classify, а не только add_start.
        info = classify_url("https://example.org/watch?v=dQw4w9WgXcQ")
        self.assertIsNone(info["platform"])
        self.assertEqual(info["kind"], "unknown")
        self.assertIsNone(info["video_id"])
        # Без схемы хост всё равно узнаётся - youtube-правила работают.
        info = classify_url("youtube.com/watch?v=dQw4w9WgXcQ")
        self.assertEqual(info["platform"], "youtube")
        self.assertEqual(info["kind"], "video")
        # Текст без хоста - исторический youtube-дефолт (поведение не меняется).
        self.assertEqual(classify_url("просто текст")["platform"], "youtube")

    def test_mix_detection(self):
        self.assertEqual(playlist_kind("RDMMdQw4w9WgXcQ"), "mix")
        self.assertEqual(playlist_kind("PLrAXtmRdnEQy6nuLMOV8u4"), "remote")


class TestClassifyPh(unittest.TestCase):
    """PH1: классификация PornHub-ссылок (своя платформа)."""

    def test_viewkey_is_video(self):
        info = classify_url(
            "https://www.pornhub.com/view_video.php?viewkey=ph5f12ab34cd567")
        self.assertEqual(info["platform"], "pornhub")
        self.assertEqual(info["kind"], "video")
        self.assertEqual(info["video_id"], "ph5f12ab34cd567")

    def test_embed_form_is_video(self):
        info = classify_url("https://www.pornhub.com/embed/ph5f12ab34cd567")
        self.assertEqual(info["kind"], "video")
        self.assertEqual(info["video_id"], "ph5f12ab34cd567")

    def test_tag_page(self):
        info = classify_url("https://www.pornhub.com/video/tag/anal")
        self.assertEqual(info["kind"], "tag")
        self.assertEqual(info["tag"], "anal")

    def test_short_numeric_playlist(self):
        info = classify_url("https://www.pornhub.com/playlist?id=98765432")
        self.assertEqual(info["kind"], "playlist")
        self.assertEqual(info["playlist_id"], "98765432")

    def test_profiles_are_channels(self):
        for url, handle in (
                ("https://www.pornhub.com/video/uploaded?user=someguy",
                 "someguy"),
                ("https://www.pornhub.com/pornstar/some-star/videos/uploaded",
                 "some-star"),
                ("https://www.pornhub.com/model/some-model", "some-model")):
            info = classify_url(url)
            self.assertEqual(info["platform"], "pornhub", url)
            self.assertEqual(info["kind"], "channel", url)
            self.assertEqual(info["handle"], handle, url)

    def test_youtube_untouched(self):
        info = classify_url("https://www.youtube.com/watch?v=dQw4w9WgXcQ")
        self.assertEqual(info["platform"], "youtube")
        self.assertEqual(info["kind"], "video")


class TestPlatformRegistry(unittest.TestCase):
    """P1: реестр площадок - матчинг хостов и юр-флаги."""

    def test_host_matching(self):
        from app import platforms
        self.assertEqual(platforms.by_host("www.youtube.com")["id"],
                         "youtube")
        self.assertEqual(platforms.by_host("m.youtu.be")["id"], "youtube")
        self.assertEqual(platforms.by_host("www.pornhub.com")["id"],
                         "pornhub")
        # зеркала PH, которые знает и yt-dlp (живая ссылка юзера)
        self.assertEqual(platforms.by_host("rt.pornhub.org")["id"],
                         "pornhub")
        self.assertEqual(platforms.by_host("pornhub.net")["id"], "pornhub")
        # домен в середине чужого хоста - не площадка
        self.assertIsNone(platforms.by_host("evilyoutube.com.example.org"))
        self.assertIsNone(platforms.by_host(""))
        self.assertIsNone(platforms.by_host("example.org"))

    def test_rt_mirror_link_classifies(self):
        info = classify_url(
            "https://rt.pornhub.org/view_video.php?viewkey=698a3d3b0e335")
        self.assertEqual(info["platform"], "pornhub")
        self.assertEqual(info["kind"], "video")
        self.assertEqual(info["video_id"], "698a3d3b0e335")

    def test_adult_flags(self):
        from app import platforms
        self.assertTrue(platforms.is_adult("pornhub"))
        self.assertFalse(platforms.is_adult("youtube"))
        self.assertFalse(platforms.is_adult("нет-такой"))
        self.assertEqual(platforms.adult_ids(),
                         ("pornhub", "kemono", "coomer", "pawchive",
                          "hitomi", "hentaichan"))


class TestClassifyVk(unittest.TestCase):
    """P5: классификация VK-ссылок."""

    def test_video_forms(self):
        cases = {
            "https://vk.com/video?z=video-1015_44": "-1015_44",
            "https://vk.com/video?z=-1015_44": "-1015_44",
            "https://vk.com/video-1015_44": "-1015_44",
            "https://vk.com/video/-1015_44": "-1015_44",
            "https://vkvideo.ru/video-99_1": "-99_1",
            "https://vk.com/absolut_video/clip99_1": "99_1",
        }
        for url, vid in cases.items():
            info = classify_url(url)
            self.assertEqual(info["platform"], "vk", url)
            self.assertEqual(info["kind"], "video", url)
            self.assertEqual(info["video_id"], vid, url)

    def test_channel_form(self):
        info = classify_url("https://vk.com/python")
        self.assertEqual(info["kind"], "channel")
        self.assertEqual(info["handle"], "python")
        info = classify_url("https://vk.com/club12345")
        self.assertEqual(info["kind"], "channel")

    def test_reserved_paths_are_unknown(self):
        self.assertEqual(classify_url("https://vk.com/search")["kind"],
                         "unknown")

    def test_video_url_canon(self):
        from app.metadata import video_url
        self.assertEqual(video_url("vk", "-1015_44"),
                         "https://vk.com/video-1015_44")
        self.assertEqual(video_url("pornhub", "ph5x1"),
                         "https://www.pornhub.com/view_video.php?viewkey=ph5x1")
        self.assertEqual(video_url("youtube", "dQw4w9WgXcQ"),
                         "https://www.youtube.com/watch?v=dQw4w9WgXcQ")


class TestClassifyKemono(unittest.TestCase):
    """Kemono-семейство: пост/канал/тег/поиск и составной remote_id."""

    HOSTS = {"kemono.cr": "kemono", "coomer.st": "coomer",
             "pawchive.pw": "pawchive", "pawchive.st": "pawchive"}

    def test_post_is_video_with_composite_id(self):
        for host, platform in self.HOSTS.items():
            info = classify_url(f"https://{host}/patreon/user/artist/post/42")
            self.assertEqual(info["platform"], platform, host)
            self.assertEqual(info["kind"], "video", host)
            # id поста уникален только в пределах сервиса - составной.
            self.assertEqual(info["video_id"], "patreon:artist:42", host)

    def test_channel_form(self):
        for host, platform in self.HOSTS.items():
            info = classify_url(f"https://{host}/fanbox/user/author")
            self.assertEqual(info["platform"], platform, host)
            self.assertEqual(info["kind"], "channel", host)
            self.assertEqual(info["channel_id"], "fanbox:author", host)
            self.assertEqual(info["handle"], "author", host)

    def test_encoded_creator_is_decoded(self):
        info = classify_url(
            "https://kemono.cr/patreon/user/%D0%90%D0%BB%D0%B8%D1%81%D0%B0"
            "/post/7")
        self.assertEqual(info["kind"], "video")
        self.assertEqual(info["video_id"], "patreon:Алиса:7")

    def test_tag_is_a_source_and_search_stays_catalog_only(self):
        # Тег - обычный источник (sources.SUPPORTED): add-flow его принимает.
        tag = classify_url("https://kemono.cr/posts?tag=test")
        self.assertEqual(tag["platform"], "kemono")
        self.assertEqual(tag["kind"], "tag")
        self.assertEqual(tag["tag"], "test")
        # Поиск остаётся каталогу: query-поля у классификатора нет.
        search = classify_url("https://coomer.st/posts?q=hello")
        self.assertEqual(search["kind"], "unknown")
        self.assertIsNone(search["tag"])

    def test_service_paths_are_not_channels(self):
        for url in ("https://kemono.cr/api/v1/patreon/user/artist",
                    "https://kemono.cr/posts",
                    "https://kemono.cr/patreon/user/artist/profile"):
            self.assertEqual(classify_url(url)["kind"], "unknown", url)

    def test_composite_id_roundtrip(self):
        from app.metadata import (kemono_channel_id, kemono_video_id,
                                  split_kemono_channel_id,
                                  split_kemono_video_id)
        self.assertEqual(kemono_video_id("Patreon", "artist", "42"),
                         "patreon:artist:42")
        self.assertEqual(split_kemono_video_id("patreon:artist:42"),
                         ("patreon", "artist", "42"))
        # creator с двоеточием не ломает схему: service - первый,
        # post - последний, остальное - creator.
        self.assertEqual(split_kemono_video_id("a:b:c:d"), ("a", "b:c", "d"))
        self.assertIsNone(split_kemono_video_id("a:b"))
        self.assertIsNone(split_kemono_video_id(""))
        self.assertEqual(kemono_channel_id("fanbox", "author"),
                         "fanbox:author")
        self.assertEqual(split_kemono_channel_id("fanbox:author"),
                         ("fanbox", "author"))
        self.assertEqual(split_kemono_channel_id("fanbox:a:b"),
                         ("fanbox", "a:b"))
        self.assertIsNone(split_kemono_channel_id("fanbox"))

    def test_video_url_is_canonical_and_roundtrips(self):
        from app.metadata import video_url
        info = classify_url("https://pawchive.st/fanbox/user/author/post/7")
        self.assertEqual(video_url(info["platform"], info["video_id"]),
                         "https://pawchive.pw/fanbox/user/author/post/7")
        self.assertEqual(video_url("coomer", "onlyfans:x:9"),
                         "https://coomer.st/onlyfans/user/x/post/9")
        # Битый составной id не превращается в youtube-шаблон.
        self.assertIsNone(video_url("kemono", "не-id"))

    def test_channel_ref_keeps_composite_id(self):
        from app.metadata import channel_ref
        ref = channel_ref({"channel_id": "patreon:artist",
                           "channel": "Artist", "uploader": "artist"},
                          "kemono")
        self.assertEqual(ref["remote_id"], "patreon:artist")
        self.assertEqual(ref["url"],
                         "https://kemono.cr/patreon/user/artist")
        self.assertFalse(ref["fallback"])


class TestClassifyHitomi(unittest.TestCase):
    """Hitomi.la: галерея/читалка/артист/каталоги и id строкой."""

    def test_gallery_forms_are_video(self):
        cases = {
            # канонический тип-префиксный URL (со языком и без)
            "https://hitomi.la/manga/some-title-english-123456.html": "123456",
            "https://hitomi.la/doujinshi/another_title-98765.html": "98765",
            "https://hitomi.la/anime/some-anime-777.html": "777",
            # короткая форма и читалка
            "https://hitomi.la/galleries/424242.html": "424242",
            "https://hitomi.la/reader/777.html#page-3": "777",
        }
        for url, vid in cases.items():
            info = classify_url(url)
            self.assertEqual(info["platform"], "hitomi", url)
            self.assertEqual(info["kind"], "video", url)
            self.assertEqual(info["video_id"], vid, url)
            self.assertIsInstance(info["video_id"], str, url)

    def test_artist_is_channel(self):
        info = classify_url("https://hitomi.la/artist/some%20artist-all.html")
        self.assertEqual(info["platform"], "hitomi")
        self.assertEqual(info["kind"], "channel")
        self.assertEqual(info["handle"], "some artist")
        self.assertEqual(info["channel_id"], "artist:some artist")

    def test_catalogs_are_tags(self):
        for area, name in (("tag", "big breasts"), ("series", "fate"),
                           ("character", "saber"), ("group", "type-moon"),
                           ("type", "manga")):
            url = (f"https://hitomi.la/{area}/{name}-all.html"
                   .replace(" ", "%20"))
            info = classify_url(url)
            self.assertEqual(info["platform"], "hitomi", url)
            self.assertEqual(info["kind"], "tag", url)
            self.assertEqual(info["tag"], name, url)

    def test_search_and_unknown(self):
        info = classify_url("https://hitomi.la/search.html?tag=big%20breasts")
        self.assertEqual(info["platform"], "hitomi")
        self.assertEqual(info["kind"], "unknown")
        # Чужой первый сегмент - не галерея.
        self.assertEqual(
            classify_url("https://hitomi.la/whatever/x-123.html")["kind"],
            "unknown")

    def test_helpers_and_video_url(self):
        from app.metadata import (hitomi_channel_id, hitomi_channel_url,
                                  hitomi_gallery_id, hitomi_list_target,
                                  split_hitomi_channel_id, video_url)
        self.assertEqual(video_url("hitomi", 123456),
                         "https://hitomi.la/galleries/123456.html")
        self.assertEqual(hitomi_gallery_id(123), "123")
        self.assertEqual(hitomi_gallery_id("abc-456"), "456")
        self.assertIsNone(hitomi_gallery_id("nope"))
        self.assertEqual(hitomi_channel_id("a"), "artist:a")
        self.assertIsNone(hitomi_channel_id(""))
        self.assertEqual(split_hitomi_channel_id("artist:some artist"),
                         "some artist")
        self.assertIsNone(split_hitomi_channel_id("artist"))
        self.assertEqual(hitomi_channel_url("some artist"),
                         "https://hitomi.la/artist/some%20artist-all.html")
        self.assertEqual(
            hitomi_list_target("https://hitomi.la/tag/female:x-english.html"),
            ("tag", "female:x", "english"))
        self.assertIsNone(hitomi_list_target("https://hitomi.la/reader/1.html"))

    def test_channel_ref_keeps_hitomi_artist(self):
        from app.metadata import channel_ref
        ref = channel_ref({"channel_id": "artist:Some Artist",
                           "channel": "Some Artist"}, "hitomi")
        self.assertEqual(ref["remote_id"], "artist:Some Artist")
        self.assertEqual(ref["url"],
                         "https://hitomi.la/artist/Some%20Artist-all.html")
        self.assertFalse(ref["fallback"])
        # Без составного id - None, а не канал-призрак из заголовка.
        self.assertIsNone(channel_ref({"channel": "Some Artist"}, "hitomi"))


class TestClassifyHentaiChan(unittest.TestCase):
    """HentaiChan: медиа-посты, серия, читалка, каталоги и тип в remote_id."""

    VIDEO = "01d1664b-4d93-48db-a555-c8262a2a38ee"
    IMAGE = "0005a63f-c13a-47af-9a47-3ca624c35177"

    def test_video_post(self):
        info = classify_url(f"https://hentaichan.cc/videos/{self.VIDEO}")
        self.assertEqual(info["platform"], "hentaichan")
        self.assertEqual(info["kind"], "video")
        # Тип в remote_id: UUID видео и картинки - независимые пространства.
        self.assertEqual(info["video_id"], f"video:{self.VIDEO}")

    def test_image_post_and_image_tag(self):
        info = classify_url(f"https://hentaichan.cc/images/{self.IMAGE}")
        self.assertEqual(info["platform"], "hentaichan")
        self.assertEqual(info["kind"], "video")
        self.assertEqual(info["video_id"], f"image:{self.IMAGE}")
        tag = classify_url("https://hentaichan.cc/images/big-breasts")
        self.assertEqual(tag["kind"], "tag")
        self.assertEqual(tag["tag"], "big-breasts")

    def test_manga_is_playlist(self):
        info = classify_url("https://hentaichan.cc/manga/-10")
        self.assertEqual(info["kind"], "playlist")
        self.assertEqual(info["playlist_id"], "-10")

    def test_reader_is_video_but_never_fetched(self):
        # classify знает читалку как видео; запрет запроса держит sources
        # (robots.txt: Disallow /read/*).
        info = classify_url("https://hentaichan.cc/read/-10")
        self.assertEqual(info["kind"], "video")
        self.assertEqual(info["video_id"], "-10")

    def test_catalogs(self):
        tags = classify_url("https://hentaichan.cc/catalog/tags/ahegao")
        self.assertEqual(tags["kind"], "tag")
        self.assertEqual(tags["tag"], "ahegao")
        for section, role in (("authors", "author"),
                              ("translators", "translator")):
            info = classify_url(f"https://hentaichan.cc/catalog/{section}/x")
            self.assertEqual(info["kind"], "channel", section)
            self.assertEqual(info["handle"], "x", section)
            self.assertEqual(info["channel_id"], f"{role}:x", section)

    def test_search_sections_and_profile_are_unknown(self):
        # Не документированные цели добавления: честный unknown, не догадка.
        for url in ("https://hentaichan.cc/catalog?q=test&page=2",
                    "https://hentaichan.cc/catalog/series/x",
                    "https://hentaichan.cc/catalog/type/manga",
                    f"https://hentaichan.cc/profile/{self.VIDEO}"):
            self.assertEqual(classify_url(url)["kind"], "unknown", url)

    def test_video_url_by_type_prefix(self):
        from app.metadata import video_url
        self.assertEqual(video_url("hentaichan", f"video:{self.VIDEO}"),
                         f"https://hentaichan.cc/videos/{self.VIDEO}")
        self.assertEqual(video_url("hentaichan", f"image:{self.IMAGE}"),
                         f"https://hentaichan.cc/images/{self.IMAGE}")
        # Без типа - честно None, а не youtube-шаблон.
        self.assertIsNone(video_url("hentaichan", self.VIDEO))

    def test_channel_helpers(self):
        from app.metadata import (hentaichan_channel_id,
                                  hentaichan_channel_url,
                                  split_hentaichan_channel_id)
        self.assertEqual(hentaichan_channel_id("author", "x"), "author:x")
        self.assertEqual(hentaichan_channel_id("translator", "499"),
                         "translator:499")
        self.assertIsNone(hentaichan_channel_id("user", "x"))
        self.assertEqual(split_hentaichan_channel_id("translator:499"),
                         ("translator", "499"))
        self.assertIsNone(split_hentaichan_channel_id("user:499"))
        self.assertEqual(hentaichan_channel_url("author", "some author"),
                         "https://hentaichan.cc/catalog/authors/some%20author")
        self.assertIsNone(hentaichan_channel_url("user", "x"))

    def test_channel_ref_keeps_composite_id(self):
        from app.metadata import channel_ref
        ref = channel_ref({"channel_id": "translator:499",
                           "channel": "Kogane no Doragon"}, "hentaichan")
        self.assertEqual(ref["remote_id"], "translator:499")
        self.assertEqual(ref["url"],
                         "https://hentaichan.cc/catalog/translators/499")
        self.assertFalse(ref["fallback"])
        # Без составного id - None, а не канал-призрак из заголовка.
        self.assertIsNone(channel_ref({"channel": "Автор"}, "hentaichan"))


class TestClassifyPixiv(unittest.TestCase):
    """Pixiv: работы, авторы, id-схемы и канонические URL."""

    def test_artwork_forms_are_video(self):
        for url in ("https://www.pixiv.net/artworks/123456",
                    "https://www.pixiv.net/en/artworks/123456",
                    "https://pixiv.net/artworks/123456"):
            info = classify_url(url)
            self.assertEqual(info["platform"], "pixiv", url)
            self.assertEqual(info["kind"], "video", url)
            # Тип работы ссылка не знает: честный локатор, composite - в info.
            self.assertEqual(info["video_id"], "artwork:123456", url)

    def test_user_is_channel(self):
        for url in ("https://www.pixiv.net/users/42",
                    "https://www.pixiv.net/en/users/42/artworks"):
            info = classify_url(url)
            self.assertEqual(info["platform"], "pixiv", url)
            self.assertEqual(info["kind"], "channel", url)
            self.assertEqual(info["channel_id"], "user:42", url)
            self.assertEqual(info["handle"], "42", url)

    def test_other_forms_are_unknown(self):
        for url in ("https://www.pixiv.net/novel/show.php?id=7",
                    "https://www.pixiv.net/tags/x",
                    "https://www.pixiv.net/artworks/not-a-number"):
            self.assertEqual(classify_url(url)["kind"], "unknown", url)

    def test_id_schemes(self):
        from app.metadata import (pixiv_artwork_id, pixiv_channel_id,
                                  pixiv_channel_url, pixiv_work_id,
                                  split_pixiv_artwork_id,
                                  split_pixiv_channel_id,
                                  split_pixiv_work_id)
        self.assertEqual(pixiv_artwork_id("100"), "artwork:100")
        self.assertIsNone(pixiv_artwork_id("x"))
        self.assertEqual(split_pixiv_artwork_id("artwork:100"), "100")
        self.assertIsNone(split_pixiv_artwork_id("artwork:x"))
        self.assertEqual(pixiv_work_id("manga", "200"), "manga:200")
        self.assertIsNone(pixiv_work_id("novel", "200"))
        self.assertEqual(split_pixiv_work_id("ugoira:9"), ("ugoira", "9"))
        self.assertIsNone(split_pixiv_work_id("novel:9"))
        self.assertEqual(pixiv_channel_id(42), "user:42")
        self.assertIsNone(pixiv_channel_id("автор"))
        self.assertEqual(split_pixiv_channel_id("user:42"), "42")
        self.assertIsNone(split_pixiv_channel_id("artist:42"))
        self.assertEqual(pixiv_channel_url(42),
                         "https://www.pixiv.net/users/42")
        self.assertIsNone(pixiv_channel_url("автор"))

    def test_video_url_roundtrip(self):
        from app.metadata import video_url
        self.assertEqual(video_url("pixiv", "illust:100"),
                         "https://www.pixiv.net/artworks/100")
        self.assertEqual(video_url("pixiv", "manga:200"),
                         "https://www.pixiv.net/artworks/200")
        # Локатор ссылки - не remote_id записи: шаблон не выдумывается.
        self.assertIsNone(video_url("pixiv", "artwork:100"))
        # Чужая площадка без шаблона - None, а не youtube-адрес.
        self.assertIsNone(video_url("unknown-site", "x"))

    def test_channel_ref_keeps_pixiv_user(self):
        from app.metadata import channel_ref
        ref = channel_ref({"channel_id": "user:42", "channel": "Автор"},
                          "pixiv")
        self.assertEqual(ref["remote_id"], "user:42")
        self.assertEqual(ref["url"], "https://www.pixiv.net/users/42")
        self.assertFalse(ref["fallback"])
        self.assertIsNone(channel_ref({"channel": "Автор"}, "pixiv"))


class TestNormalizeVideo(unittest.TestCase):
    def test_columns(self):
        data = normalize_video({
            "id": "dQw4w9WgXcQ", "title": "  Клип  ",
            "upload_date": "20091025", "duration": 213, "view_count": "100",
            "description": "", "channel_id": "UCuAXFkgsw1L7xaCfnd5JJOw",
            "channel": "Autor", "thumbnail": "https://i.ytimg.com/x.jpg",
            "formats": [{"format_id": "18"}] * 50,
        })
        self.assertEqual(data["key"], video_key("youtube", "dQw4w9WgXcQ"))
        self.assertEqual(data["title"], "Клип")            # без лишних пробелов
        self.assertEqual(data["uploaded_at"], "2009-10-25")
        self.assertEqual(data["duration_s"], 213)
        self.assertEqual(data["view_count"], 100)
        self.assertIsNone(data["description"])              # "" -> None
        self.assertEqual(data["channel"]["remote_id"], "UCuAXFkgsw1L7xaCfnd5JJOw")
        self.assertEqual(data["thumb_url"], "https://i.ytimg.com/x.jpg")

    def test_slim_drops_bulk(self):
        # Списки форматов и субтитров не должны жить в БД: 50 форматов -
        # это десятки килобайт на каждое видео.
        raw = slim_info({"title": "A", "formats": [{"x": 1}] * 50,
                         "automatic_captions": {"en": ["u"] * 30},
                         "description": "text"})
        parsed = json.loads(raw)
        self.assertNotIn("formats", parsed)
        self.assertNotIn("automatic_captions", parsed)
        self.assertEqual(parsed["formats_count"], 50)
        self.assertEqual(parsed["captions_available"], ["en"])
        self.assertEqual(parsed["description"], "text")

    def test_missing_channel_is_none(self):
        data = normalize_video({"id": "x", "title": "t"})
        self.assertIsNone(data["channel"])

    def test_metrics_and_release_date(self):
        # Дата ВЫХОДА (release_date) важнее даты загрузки: у премьер они
        # расходятся, и зрелю интересует выход. Счётчики - в колонки.
        data = normalize_video({
            "id": "x", "title": "t",
            "release_date": "20210604", "upload_date": "20220714",
            "like_count": 6841, "comment_count": "38", "view_count": 5,
        })
        self.assertEqual(data["uploaded_at"], "2021-06-04")
        self.assertEqual(data["like_count"], 6841)
        self.assertEqual(data["comment_count"], 38)
        # Без release - как раньше, по дате загрузки.
        data = normalize_video({"id": "x", "upload_date": "20220714"})
        self.assertEqual(data["uploaded_at"], "2022-07-14")


class TestFlatEntry(unittest.TestCase):
    """Запись снапшота: полный режим приносит больше полей, быстрый - меньше."""

    def test_full_entry_carries_metrics(self):
        item = flat_entry({
            "id": "dQw4w9WgXcQ", "title": "Клип", "duration": 213,
            "view_count": 100, "like_count": 42, "comment_count": 7,
            "release_date": "20210604", "upload_date": "20220714",
            "description": "Описание", "category": "Музыка",
        }, position=1)
        self.assertEqual(item["remote_id"], "dQw4w9WgXcQ")
        self.assertEqual(item["uploaded_at"], "2021-06-04")
        self.assertEqual(item["like_count"], 42)
        self.assertEqual(item["comment_count"], 7)
        self.assertEqual(item["description"], "Описание")
        self.assertEqual(item["category"], "Музыка")
        # Сырой info уезжает в raw_json (в быстром режиме он тонкий,
        # но upsert full=False старую богатую карточку им не затирает).
        parsed = json.loads(item["raw"])
        self.assertEqual(parsed["title"], "Клип")

    def test_fast_entry_takes_thumb_from_thumbnails(self):
        # Плоский список не отдаёт scalar thumbnail - берём из списка.
        item = flat_entry({
            "id": "vid000000001", "title": "V", "duration": 10,
            "view_count": 5,
            "thumbnails": [{"url": "https://i.ytimg.com/1.jpg"},
                           {"url": "https://i.ytimg.com/2.jpg"}],
        }, position=2)
        self.assertEqual(item["thumb"], "https://i.ytimg.com/2.jpg")
        self.assertIsNone(item["like_count"])       # быстрый режим их не даёт
        self.assertIsNone(item["description"])

    def test_unavailable_hole(self):
        item = flat_entry(None, position=3)
        self.assertTrue(item["unavailable"])
        self.assertIsNone(item["remote_id"])

    def test_webpage_fallback_follows_platform(self):
        # Чужой площадке - её адрес, а не всегда youtube-шаблон.
        item = flat_entry({"id": "-1015_44"}, position=1, platform="vk")
        self.assertEqual(item["webpage_url"], "https://vk.com/video-1015_44")
        item = flat_entry({"id": "illust:100"}, position=1, platform="pixiv")
        self.assertEqual(item["webpage_url"],
                         "https://www.pixiv.net/artworks/100")
        # Площадка без шаблона - честно None, а не youtube-адрес.
        item = flat_entry({"id": "abc"}, position=1, platform="unknown-site")
        self.assertIsNone(item["webpage_url"])
        # YouTube остаётся как был.
        item = flat_entry({"id": "dQw4w9WgXcQ"}, position=1)
        self.assertEqual(item["webpage_url"],
                         "https://www.youtube.com/watch?v=dQw4w9WgXcQ")


class TestFormats(unittest.TestCase):
    def test_human_size(self):
        self.assertEqual(human_size(512), "512 Б")
        self.assertEqual(human_size(2048), "2.0 КиБ")

    def test_sanitize_windows_names(self):
        self.assertNotIn(":", sanitize_name("a:b/c"))
        self.assertEqual(sanitize_name("   "), "_")
        # Зарезервированные имена Windows нельзя использовать как есть.
        self.assertTrue(sanitize_name("CON").startswith("_"))
        # Хвостовая точка: Windows её молча срезает - мы лучше заранее.
        self.assertEqual(sanitize_name("имя."), "имя")


if __name__ == "__main__":
    unittest.main()
