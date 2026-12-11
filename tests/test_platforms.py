"""Реестр площадок: записи Kemono-семейства (kemono/coomer/pawchive).

Юр-флаги - та же нейтральная механика, что у прочих площадок: adult
включает гейт 18+, account подсказывает вход, token_capability - что
площадка принимает вместо «подтвердите, что не бот».
"""

import unittest

from app import platforms


class TestKemonoFamilyRegistry(unittest.TestCase):
    def test_entries(self):
        expected = {
            "kemono": ("Kemono", ("kemono.cr",)),
            "coomer": ("Coomer", ("coomer.st",)),
            "pawchive": ("Pawchive", ("pawchive.pw", "pawchive.st")),
        }
        for platform_id, (label, domains) in expected.items():
            item = platforms.by_id(platform_id)
            self.assertIsNotNone(item, platform_id)
            self.assertEqual(item["label"], label)
            self.assertEqual(tuple(item["domains"]), domains, platform_id)
            # Смешанный контент без гейта площадки - помечаем взрослой;
            # adult-вкладка и гейт 18+ решают сами.
            self.assertTrue(item["adult"], platform_id)
            self.assertFalse(item["account"], platform_id)
            self.assertIsNone(item["token_capability"], platform_id)

    def test_host_matching(self):
        cases = {
            "kemono.cr": "kemono",
            "www.kemono.cr": "kemono",
            "coomer.st": "coomer",
            "pawchive.pw": "pawchive",
            "pawchive.st": "pawchive",
            "n1.pawchive.pw": "pawchive",
        }
        for host, expected in cases.items():
            self.assertEqual(platforms.by_host(host)["id"], expected, host)
        # Зеркала, которые больше не резолвятся, - не площадка.
        self.assertIsNone(platforms.by_host("kemono.su"))
        self.assertIsNone(platforms.by_host("kemono.party"))
        self.assertIsNone(platforms.by_host("coomer.su"))

    def test_adult_flags(self):
        for platform_id in ("kemono", "coomer", "pawchive"):
            self.assertTrue(platforms.is_adult(platform_id), platform_id)
            self.assertIn(platform_id, platforms.adult_ids())
        self.assertIn("pornhub", platforms.adult_ids())
        self.assertFalse(platforms.is_adult("youtube"))


class TestHentaiChanRegistry(unittest.TestCase):
    def test_entry(self):
        item = platforms.by_id("hentaichan")
        self.assertIsNotNone(item)
        self.assertEqual(item["label"], "Хентай Чан")
        self.assertEqual(tuple(item["domains"]), ("hentaichan.cc",))
        self.assertTrue(item["adult"])
        # Анонимное чтение работает; вход - для реакций и загрузки.
        self.assertTrue(item["account"])
        self.assertIsNone(item["token_capability"])

    def test_host_matching(self):
        cases = {
            "hentaichan.cc": "hentaichan",
            "www.hentaichan.cc": "hentaichan",
            "cdn.hentaichan.cc": "hentaichan",
            # from. - редиректор коротких ссылок того же сайта (поддомен).
            "from.hentaichan.cc": "hentaichan",
        }
        for host, expected in cases.items():
            self.assertEqual(platforms.by_host(host)["id"], expected, host)
        # hentaichan.live - другой сайт, его в реестре нет.
        self.assertIsNone(platforms.by_host("hentaichan.live"))
        self.assertIsNone(platforms.by_host("example.org"))

    def test_adult_flags(self):
        self.assertTrue(platforms.is_adult("hentaichan"))
        self.assertIn("hentaichan", platforms.adult_ids())


class TestHitomiRegistry(unittest.TestCase):
    def test_entry(self):
        item = platforms.by_id("hitomi")
        self.assertIsNotNone(item)
        self.assertEqual(item["label"], "Hitomi.la")
        self.assertEqual(tuple(item["domains"]), ("hitomi.la",))
        self.assertTrue(item["adult"])
        self.assertFalse(item["account"])
        self.assertIsNone(item["token_capability"])

    def test_host_matching(self):
        self.assertEqual(platforms.by_host("hitomi.la")["id"], "hitomi")
        self.assertEqual(platforms.by_host("www.hitomi.la")["id"], "hitomi")
        # CDN - не страница площадки: его нет в реестре доменов.
        self.assertIsNone(
            platforms.by_host("ltn.gold-usergeneratedcontent.net"))
        self.assertIsNone(
            platforms.by_host("tn.gold-usergeneratedcontent.net"))

    def test_adult_flags(self):
        self.assertTrue(platforms.is_adult("hitomi"))
        self.assertIn("hitomi", platforms.adult_ids())


class TestPixivRegistry(unittest.TestCase):
    def test_entry(self):
        item = platforms.by_id("pixiv")
        self.assertIsNotNone(item)
        self.assertEqual(item["label"], "Pixiv")
        self.assertEqual(tuple(item["domains"]), ("pixiv.net",))
        # Смешанный контент: R-18 решает возрастная настройка самой площадки.
        self.assertFalse(item["adult"])
        # AJAX API требует PHPSESSID.
        self.assertTrue(item["account"])
        self.assertIsNone(item["token_capability"])

    def test_host_matching(self):
        for host in ("pixiv.net", "www.pixiv.net", "en.pixiv.net"):
            self.assertEqual(platforms.by_host(host)["id"], "pixiv", host)
        # CDN картинок - не страница площадки.
        self.assertIsNone(platforms.by_host("i.pximg.net"))
        self.assertIsNone(platforms.by_host("example.org"))


class TestVkRegistry(unittest.TestCase):
    def test_mail_ru_is_not_every_subdomain(self):
        # my.mail.ru - видео-портал VK; прочие поддомены mail.ru - не VK.
        self.assertEqual(platforms.by_host("my.mail.ru")["id"], "vk")
        self.assertEqual(platforms.by_host("video.my.mail.ru")["id"], "vk")
        self.assertIsNone(platforms.by_host("cloud.mail.ru"))
        self.assertIsNone(platforms.by_host("mail.ru"))


class TestPawchiveRegistry(unittest.TestCase):
    def test_mirror_page_but_canonical_api_host(self):
        from app import metadata
        self.assertEqual(platforms.by_host("pawchive.st")["id"], "pawchive")
        # Страница-зеркало .st, а API/медиа всегда на .pw.
        self.assertEqual(metadata.kemono_host("pawchive"), "pawchive.pw")


if __name__ == "__main__":
    unittest.main()
