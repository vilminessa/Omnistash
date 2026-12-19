"""Фасад Api: HTTPS-сервер (docs/SERVER-CLIENT.md) и headless-запуск.

Паттерн унаследован от Synfronia: клиент не считает ничего сам, он раз в
полсекунды спрашивает poll(since) и рисует снимок. Здесь живут:

  * состояние воркера скана (полоса прогресса, кнопка «Отмена»);
  * кольцевой журнал строк - отдаётся дельтой с last-курсора;
  * настройки: чтение с проверкой mtime (правки файла снаружи видны сразу);
  * «тяжёлые» агрегаты (stats/tree/sources) - не чаще раза в секунду,
    чтобы GROUP BY по большой библиотеке не жрал половину ядра на опросе.

С 09.11.2026 окно программы - Flutter (omnistash_ui.exe,
docs/FLUTTER-TRANSITION.md); pywebview-окна не поднимаются вовсе, нативные
диалоговые цели удалены из Api (app/http/scopes.py:NATIVE - честный отказ
для устаревших клиентов), вход OAuth идёт через системный браузер машины
сервера, куки - содержимое в запросе (§2).

С 08.12.2026 доменные методы Api разложены по миксинам пакета app/api/
(один файл - один домен): здесь остаются точка входа, журнал, общие
константы и тонкие делегаты публичных имён. Тела методов не менялись.
"""

from __future__ import annotations

import base64
import os
import subprocess
from collections import OrderedDict
import sys
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlparse

from . import __version__, avatars, indexer, migrate as migrate_mod, repo, settings
from . import downloader as downloader_mod
from . import ffmpeg_installer as ffmpeg_mod
from . import google_auth
from . import i18n as i18n_mod
from . import legal as legal_mod
from . import catalog
from . import data_api
from . import oauth
from . import platforms as platforms_mod
from . import repack as repack_mod
from . import schedule as schedule_mod
from . import settings_schema, sources
from . import storages as storages_mod
from . import themes as themes_mod
from . import wormhole as wormhole_mod
from . import verify as verify_mod
from .mesh import dht as mesh_dht
from .mesh import channel as mesh_channel
from .mesh import client as mesh_client
from .mesh import feedback as mesh_feedback
from .mesh import fetch as mesh_fetch
from .mesh import firewall as mesh_firewall
from .mesh import identity as mesh_identity
from .mesh import mdns as mesh_mdns
from .mesh import nat as mesh_nat
from .mesh import pacing as mesh_pacing
from .mesh import server as mesh_server
from .http import bind as serve_bind
from .http import context as serve_context
from .http import pair as serve_pair
from .http import server as serve_http
from .http import tokens as serve_tokens_mod
from .db import SYNC_MODES, Database
from .metadata import normalize_video, video_url
from .paths import log_path, profile_dir
from .queue import DownloadWorker
from .util import clean_text, human_size, now_iso
from .api.core import CoreMixin, HEAVY_TTL, _sources_with_accounts
from .api.library import LibraryMixin
from .api.libraries import LibrariesMixin
from .api.bulk import BulkMixin
from .api.catalog import CatalogMixin
from .api.serve import ServeMixin
from .api.mesh import MeshMixin
from .api.peers import PeersMixin
from .api.mesh_catalog import MeshCatalogMixin
from .api.scan import ScanMixin
from .api.add import AddMixin
from .api.storage import StorageMixin
from .api.transfer import TransferMixin
from .api.verify import VerifyMixin, _fallback_url
from .api.legal import LegalMixin
from .api.ui_prefs import UiPrefsMixin
from .api.device import DeviceMixin
from .api.wormhole import WormholeMixin
from .api.ffmpeg import FfmpegMixin
from .api.accounts import AccountsMixin
from .api.faces import FacesMixin
from .api.subtitles import SubtitlesMixin
from .api.queue_sync import QueueSyncMixin

MAX_LOG = 2000          # строк в кольцевом буфере памяти
MAX_LOG_BYTES = 1_000_000   # ротация файла журнала: больше - обрезаем
KEEP_LOG_BYTES = 512_000    # сколько хвоста храним после ротации
THUMB_MAX_BYTES = 4 * 1024 * 1024   # обложку больше этой не тащим в data-URI
THUMB_BATCH_LIMIT = 100       # id за один вызов get_thumbs
# Предел кэша data-URI обложек. Один батч get_thumbs - до 100 обложек;
# на замере (100 картинок по 150 КБ) это 20,5 МБ data-URI. 64 МиБ держат
# три полных батча - несколько экранов плиток, - поэтому прокрутка назад
# не перечитывает файлы и не кодирует base64 заново. Считаем байты, а не
# записи: размеры обложек разные.
THUMB_CACHE_BYTES = 64 * 1024 * 1024
AVATAR_HISTORY_LIMIT = 20     # версий истории за один вызов get_avatar_history
THUMB_MIME = {".jpg": "image/jpeg", ".jpeg": "image/jpeg",
              ".png": "image/png", ".webp": "image/webp",
              ".avif": "image/avif"}


def _thumb_data_uri(path: str) -> str | None:
    """Локальный файл обложки -> data-URI (None: нет файла/слишком большой).

    Так, а не по URL картинки с площадки: лишний сетевой запрос и след,
    а файл уже лежит рядом с видео вместе с библиотекой.
    """
    try:
        with open(path, "rb") as handle:
            payload = handle.read(THUMB_MAX_BYTES + 1)
    except OSError:
        return None
    if len(payload) > THUMB_MAX_BYTES:
        return None
    mime = THUMB_MIME.get(os.path.splitext(path)[1].lower(),
                          "application/octet-stream")
    return ("data:" + mime + ";base64," +
            base64.b64encode(payload).decode("ascii"))


class _ThumbCache:
    """LRU data-URI обложек с пределом по байтам (потокобезопасный).

    Ключ - (путь, mtime_ns, размер): перезапись файла делает старую
    запись недостижимой (её вытеснит LRU), а не отдаёт устаревшую
    картинку. Значение - готовый data-URI: кэшируем и чтение, и base64.
    """

    def __init__(self, limit_bytes: int = THUMB_CACHE_BYTES):
        self.limit_bytes = int(limit_bytes)
        self._lock = threading.Lock()
        self._items: OrderedDict[tuple, str] = OrderedDict()
        self._bytes = 0

    def get(self, key: tuple) -> str | None:
        with self._lock:
            value = self._items.get(key)
            if value is not None:
                self._items.move_to_end(key)
            return value

    def put(self, key: tuple, value: str) -> None:
        # data-URI - ASCII: длина строки и есть байты.
        size = len(value)
        with self._lock:
            old = self._items.pop(key, None)
            if old is not None:
                self._bytes -= len(old)
            self._items[key] = value
            self._bytes += size
            # Хотя бы одна запись остаётся, даже если она больше предела:
            # иначе слишком крупная обложка вытесняла бы саму себя.
            while self._bytes > self.limit_bytes and len(self._items) > 1:
                _, dropped = self._items.popitem(last=False)
                self._bytes -= len(dropped)

    def __len__(self) -> int:
        with self._lock:
            return len(self._items)


def _thumb_key(path: str) -> tuple | None:
    """Ключ кэша: путь и версия файла; None - файла нет."""
    try:
        info = os.stat(path)
    except OSError:
        return None
    return (path, info.st_mtime_ns, info.st_size)


def _thumb_data_uri_cached(cache: _ThumbCache | None, path: str) -> str | None:
    """_thumb_data_uri через ограниченный LRU (негативные ответы не кэшируем)."""
    key = _thumb_key(path)
    if key is not None and cache is not None:
        hit = cache.get(key)
        if hit is not None:
            return hit
    data = _thumb_data_uri(path)
    if data is not None and key is not None and cache is not None:
        cache.put(key, data)
    return data


def _log_line(text: str) -> str:
    return f"[{time.strftime('%H:%M:%S')}] {text}"


class Api(CoreMixin, LibraryMixin, LibrariesMixin, BulkMixin, CatalogMixin,
          ServeMixin, MeshMixin, PeersMixin, MeshCatalogMixin, ScanMixin,
          AddMixin, StorageMixin, TransferMixin, VerifyMixin, LegalMixin,
          UiPrefsMixin, DeviceMixin, WormholeMixin, FfmpegMixin, AccountsMixin,
          QueueSyncMixin, FacesMixin, SubtitlesMixin):
    """Методы, которые вызывает JavaScript (js_api)."""

    def __init__(self) -> None:
        # Ротация журнала - до первой записи: строки запуска должны попасть
        # в файл, а не в брошенный старый хвост.
        self.rotate_log_file()
        self.db = Database()
        # Перенос старых корней (library_roots/dest_dir) в таблицу хранилищ:
        # строго до первого save(), иначе эти ключи уйдут из файла вместе с
        # убранными из схемы полями и переносить станет нечего.
        self._boot = storages_mod.bootstrap(self.db, settings.read_raw())
        # Легаси G1: одиночный google_cookies.bin -> первый аккаунт реестра.
        try:
            migrated = google_auth.migrate_legacy(settings.read_raw())
        except Exception as exc:  # noqa: BLE001 - миграция не роняет старт
            migrated = None
            # Журнала ещё нет (_lock создаётся ниже): говорим в консоль,
            # чтобы отказ миграции не выглядел как «кук не было».
            print(f"[аккаунт] миграция старых кук не выполнена: {exc}",
                  file=sys.stderr)
        if migrated:
            print(f"[аккаунт] старая копия кук перенесена в реестр "
                  f"(id {migrated})")
        # Призраки (запись без копии кук) - в реестр не попадают.
        try:
            pruned = google_auth.prune_registry().get("removed") or []
        except Exception as exc:  # noqa: BLE001 - чистка не роняет старт
            pruned = []
            print(f"[аккаунт] чистка реестра не выполнена: {exc}",
                  file=sys.stderr)
        if pruned:
            print(f"[аккаунт] убраны записи без копий кук: "
                  f"{', '.join(pruned)}")
        # Остатки временных копий кук после жёсткого падения/убивания
        # процесса (см. google_auth.sweep_orphan_cookiefiles): только наши
        # файлы и только старые - живая копия другого окна не трогается.
        try:
            swept = google_auth.sweep_orphan_cookiefiles()
        except OSError as exc:
            swept = 0
            print(f"[аккаунт] остатки временных кук не убраны: {exc}",
                  file=sys.stderr)
        if swept:
            print(f"[аккаунт] убраны остатки временных кук: {swept}")
        if self._boot.get("default") and not settings.read_raw().get(
                "default_storage_id"):
            settings.set_value("default_storage_id", self._boot["default"])
        self._boot_purged = settings.purge_transferred()
        self._lock = threading.RLock()
        # Обложки, уже прочитанные и закодированные: повторный poll тех же
        # плиток не трогает диск и не делает base64 заново (см. _ThumbCache).
        self._thumb_cache = _ThumbCache(THUMB_CACHE_BYTES)
        self._logs: list[str] = []
        self._status = "Готов."
        # Общий «занято» - множество владельцев под _lock, а не флаг одной
        # операции (см. _claim_heavy/_release_heavy): _busy - его снимок.
        self._heavy_owners: set[str] = set()
        self._busy = False
        self._scan: dict | None = None
        self._stop_scan = threading.Event()
        self._scan_thread: threading.Thread | None = None
        self._settings_cache: dict = {}
        self._settings_rev = 1
        self._heavy: dict | None = None
        self._heavy_at = 0.0
        # Добавление источника (фазы A-D): публичное состояние в self._add,
        # снапшот и план - отдельно, они большие и в JSON не должны.
        self._add: dict = {"phase": "idle", "mode": "partial", "url": "",
                           "fetch": None, "plan": None,
                           "stages": self._stages(), "result": None,
                           "error": None}
        self._add_snapshot: dict | None = None
        self._add_plan: dict | None = None
        self._add_stop = threading.Event()   # отмена фазы A (сеть)
        self._add_cancel = threading.Event()  # отмена фазы C (транзакция)
        self._add_thread: threading.Thread | None = None
        # Синхронизация источников: свой воркер и свой стоп, чтобы не
        # мешать ни добавлению, ни переиндексации.
        self._sync: dict = {"running": False, "index": 0, "total": 0,
                            "current": None, "fetch": None, "stage": None,
                            "results": [], "new_ids": [], "new_total": 0,
                            "queued": 0, "error": None}
        self._sync_stop = threading.Event()
        self._sync_thread: threading.Thread | None = None
        # Перенос между хранилищами: свой воркер, отмена между файлами.
        self._migrate: dict = {"running": False, "done": 0, "total": 0,
                               "bytes_done": 0, "bytes_total": 0, "current": "",
                               "summary": None, "errors": []}
        self._migrate_stop = threading.Event()
        self._migrate_thread: threading.Thread | None = None
        # Переупаковка (переименование по шаблону внутри хранилища).
        self._repack: dict = {"running": False, "done": 0, "total": 0,
                              "current": "", "summary": None, "error": None,
                              "errors": []}
        self._repack_stop = threading.Event()
        self._repack_thread: threading.Thread | None = None
        # Проверка целостности: сверка файлов с хешем в индексе.
        self._verify: dict = {"running": False, "done": 0, "total": 0,
                              "current": "", "checked": 0, "filled": 0,
                              "broken": [], "broken_total": 0,
                              "missing": [], "missing_total": 0,
                              "summary": None, "error": None}
        self._verify_stop = threading.Event()
        self._verify_thread: threading.Thread | None = None
        # Обновление метаданных: подтянуть с площадки лайки/комменты/даты
        # по уже известным видео - без перекачки файлов.
        self._refresh: dict = {"running": False, "done": 0, "total": 0,
                               "current": "", "errors": 0, "summary": None}
        self._refresh_stop = threading.Event()
        self._refresh_thread: threading.Thread | None = None
        # ffmpeg: установка ТОЛЬКО по кнопке пользователя (GPL не вшиваем).
        self._ffmpeg: dict = {"running": False, "phase": "", "pct": 0,
                              "error": None}
        self._ffmpeg_stop = threading.Event()
        self._ffmpeg_thread: threading.Thread | None = None
        # Mesh: сервер участника (поднимается только при включённом
        # участии - настройки mesh_*) и состояние запроса «видео у
        # участников» из карточки.
        config0 = self._current_settings()
        self._mesh_port = int(config0.get("mesh_port") or 38574)
        self._server_limits = (mesh_pacing.mb_to_bytes(config0.get("mesh_max_mb")),
                               mesh_pacing.mbit_to_bps(config0.get("mesh_rate_mbit")))
        self._mesh_server = mesh_server.PeerServer(
            self.db, self._mesh_port, log=self._log,
            max_bytes=self._server_limits[0],
            rate_bps=self._server_limits[1])
        # UDP-узел DHT (тот же номер порта - другой транспорт): вход в
        # сеть через публичные bootstrap-роутеры + LAN-multicast; живые
        # соседи помнятся в профиле между запусками.
        self._mesh_dht = mesh_dht.DHTNode(
            log=self._log, port=self._mesh_port,
            persist=str(profile_dir() / mesh_dht.PEER_FILE))
        # Хранилище доверия (B0): TOFU-пины адресов переносим в список
        # устройств (идемпотентно; решения человека не трогает).
        self._truststore_seed()
        self._mesh: dict = {"running": False, "video_id": None,
                            "title": "", "error": None, "summary": None}
        self._mesh_stop = threading.Event()
        self._mesh_thread: threading.Thread | None = None
        # Каталог площадки (CAT-1..CAT-4): прогон карточек грузит воркер -
        # сетевой запрос не блокирует API окна, ход виден по progress,
        # карточки приходят частями, прогон отменяем. restart складывает
        # новый запрос в pending: перехват стартует, когда старый выйдет.
        self._cat: dict = {"running": False, "platform": "", "mode": "",
                           "query": "", "page": 1, "items": [],
                           "has_more": False, "end": False, "partial": False,
                           "pages": 0, "next_page": 1,
                           "max_pages": catalog.MAX_PAGES,
                           "progress": {"done": 0, "total": 0, "cards": 0},
                           "stage": "", "error": None, "kind": None,
                           "source": "", "done_at": None}
        self._cat_pending: dict | None = None
        self._cat_stop = threading.Event()
        self._cat_thread: threading.Thread | None = None
        self._announce_thread: threading.Thread | None = None
        self._nick_thread: threading.Thread | None = None
        self._nick_dirty = False    # «ник меняли, пока объявляли»
        self._nick_last: dict = {}  # последний результат объявления ника
        self._fw_port_done: int | None = None  # правило брандмауэра: пытался
        self._dpi_hinted = False    # предупреждение про зону перехвата: раз
        # UPnP-проброс (PortMapper): живёт только при включённом участии
        # и согласии на проброс; создаётся в _mesh_apply лениво.
        self._nat: mesh_nat.PortMapper | None = None
        # mDNS (B4): объявление и поиск участников в LAN; библиотека
        # zeroconf опциональна - без неё старт честно отключается строкой
        # в журнале (см. app.mesh.mdns).
        self._mdns_announcer = None
        self._mdns_browser = None
        self._mdns_found: dict = {}   # addr -> {port, nick, ts}
        # Разовая передача по коду (B1): один процесс wormhole за раз.
        self._wormhole_busy = False
        # SAS-сверка в полёте (1.1): слова показаны, ждём подтверждения
        # человека; живёт 10 минут.
        self._sas_pending: dict | None = None
        # Health-check устройств (1.4): фоновый TLS-probe, живёт при
        # включённом участии.
        self._health = None
        # Доступ по HTTPS (SV-C S1): тот же процесс и тот же фасад Api, только
        # по сети. База, хранилища и очередь остаются здесь - слушатель ничего
        # не «переезжает». Поднимается ТОЛЬКО при включённом serve_enabled
        # (согласие человека), права решает токен со скоупами (app/http/scopes.py).
        # S6: адрес выбирает serve_bind.resolve по режиму serve_bind и согласию
        # serve_expose_consent; без согласия остаётся loopback с названной
        # причиной, а «обычный порт» требует allowlist.
        expose = serve_bind.resolve(config0.get("serve_bind"),
                                    bool(config0.get("serve_expose_consent")),
                                    config0.get("serve_allowlist"))
        self._serve_bind = expose["address"]
        self._serve_mode = expose["mode"]
        self._serve_allow = str(config0.get("serve_allowlist") or "")
        self._serve_note = expose["note"]
        self._serve_error = expose["error"]
        # Причина отказа слушателя (порт занят, TLS и т.п.) - её читает
        # serve_state и печатает dev-запуск, а не общее «включите serve_enabled».
        self._serve_listen_error = ""
        self._serve_port = int(config0.get("serve_port") or 1001)
        self._serve_limits = (mesh_pacing.mbit_to_bps(config0.get("serve_rate_mbit")),
                              int(config0.get("serve_watchers_max") or 0))
        self._serve_target = (self._serve_bind, self._serve_port,
                              self._serve_mode, self._serve_allow,
                              self._serve_limits)
        # Реестр ключей и коды привязки (S6): открываются через _build_serve_server -
        # битый файл DPAPI не роняет окно, а отказ назван в журнале.
        self._serve_tokens: serve_tokens_mod.TokenStore | None = None
        self._pairing: serve_pair.Pairing | None = None      # НЕ метод: атрибут
        self._serve_code_shown = ""      # формат последнего показанного кода
        # Один замок на цикл stop->build->start слушателя (окно и HTTP-вызов
        # server_config могут менять его одновременно).
        self._serve_lock = threading.Lock()
        # Тот же приём для mesh-сервера/DHT/UPnP: два одновременных
        # _mesh_apply иначе подняли бы два PeerServer/DHT на одном порту.
        self._mesh_lock = threading.Lock()
        # Закрытие процесса: один раз, без новых подъёмов слушателя из
        # запроса, который успел прийти в закрывающийся Api.
        self._closing = threading.Event()
        # RLock: если _close позовут из останавливаемого потока, он вернётся
        # по флагу _closed, а не встанет на собственном замке.
        self._close_lock = threading.RLock()
        self._closed = False
        self._serve_server = self._build_serve_server(
            bind=self._serve_bind, port=self._serve_port,
            limits=self._serve_limits, mode=self._serve_mode,
            allow_text=self._serve_allow, note=self._serve_note)
        self._serve_dpi_hinted = False   # подсказка про зону перехвата: раз
        # Аккаунт Google: заметка последнего входа/импорта; окно входа
        # убрано с переложением запуска (09.11.2026): вход - OAuth через
        # браузер машины сервера, куки - импорт содержимого в запросе.
        self._account_note = ""
        # Качалка: очередь живёт в таблице videos, воркер - фоновый поток.
        self.dl = DownloadWorker(self.db, self._current_settings, log=self._log)
        settings.reload_if_changed(self._settings_cache)
        self._log("Индекс открыт: " + str(self.db.path))
        # Mesh-сервер: поднимется только если участник уже включался.
        self._mesh_apply()
        # Версия сборки: в журнале всегда видно, что за exe работает
        # (значение одно на весь проект - app.__version__).
        self._log(f"Omnistash {__version__}")
        if self._boot.get("created"):
            self._log("Хранилища перенесены из настроек: "
                      f"{self._boot['created']}, без хранилища осталось "
                      f"{self._boot.get('orphans', 0)} файл(ов)")
        for path in self._boot.get("missing") or []:
            self._log(f"Старая папка не найдена и не перенесена: {path}")
        if self._boot_purged.get("purged"):
            self._log("Ключи настроек перенесены в базу: "
                      + ", ".join(self._boot_purged["purged"]))

        # Возобновление очереди: строки, поставленные прошлым запуском,
        # должны поехать сами - иначе «очередь переживает рестарт» врала бы.
        config = self._current_settings()
        pending = repo.stats(self.db.conn)["queued"]
        if config.get("resume_queue", True) and pending:
            self._log(f"Очередь возобновлена: ждут {pending}")
            self.dl.start()

        # Расписание: таймер живёт вместе с окном; для работы без окна
        # есть omnistash.py --sync под планировщик Windows (см. README).
        self.sched = schedule_mod.Scheduler(self._scheduled_scan,
                                            self._scheduled_sync,
                                            log=self._log)
        self.sched.apply_settings(config)
        self.sched.start()
        self._log(schedule_mod.describe(
            self.sched.state()["scan"], "Автоскан") + " | " +
            schedule_mod.describe(self.sched.state()["sync"], "Автосинк"))
        # Доступность хранилищ - в фоне: сетевой путь может висеть.
        # Поток обязан быть дожидаем в close(): иначе он может открыть
        # соединение уже после закрытия - файл базы останется занятым.
        self._storage_checking = False
        self._avail_thread = threading.Thread(
            target=self._availability_worker, daemon=True,
            name="omnistash-storages")
        self._avail_thread.start()
        # Доступ по HTTPS поднимается последним: обработчик вызывает тот же
        # фасад Api, и к первому запросу уже должны существовать sched,
        # _storage_checking и поток проверки хранилищ (иначе запрос из сети
        # увидел бы Api в середине __init__).
        self._serve_apply()

    # ------------------------------------------------------------------ #
    #  Служебное
    # ------------------------------------------------------------------ #

    def _log(self, text: str) -> None:
        """Строка в памяти (фасад) и в файл (переживает закрытие процесса).

        `OMNISTASH_LOG_STDOUT=1` - режим «с логами в консоль» (debug.bat [2]):
        та же строка печатается в stdout, журнал человека виден не только в
        файле. Печать вне замка: медленный stdout не должен держать блокировку
        кольцевого списка.
        """
        line = _log_line(text)
        with self._lock:
            self._logs.append(line)
            if len(self._logs) > MAX_LOG:
                del self._logs[: len(self._logs) - MAX_LOG]
            self._write_log_file(text)
        if os.environ.get("OMNISTASH_LOG_STDOUT") == "1":
            print(line)

    def _write_log_file(self, text: str) -> None:
        """Добавить строку в omnistash.log.

        Пишем с датой (в памяти дата не нужна), ошибки записи не поднимаем:
        журнал не должен ронять окно. Ротация - при старте, один раз.
        """
        try:
            with open(log_path(), "a", encoding="utf-8") as handle:
                handle.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {text}\n")
        except OSError:
            pass

    @staticmethod
    def rotate_log_file() -> None:
        """Обрезать журнал до хвоста, если он разросся.

        Файл растёт при каждом запуске (мы пишем в него всегда), поэтому
        без ротации он превратится в неподъёмный текст уже через месяц.
        """
        path = log_path()
        try:
            size = path.stat().st_size
        except OSError:
            return
        if size <= MAX_LOG_BYTES:
            return
        try:
            with open(path, "rb") as handle:
                handle.seek(-KEEP_LOG_BYTES, os.SEEK_END)
                tail = handle.read()
            path.write_bytes(
                b"--- rotated (log too big) ---\n" + tail)
        except OSError:
            pass

    # ------------------------------------------------------------------ #
    #  API для окна
    # ------------------------------------------------------------------ #

    def get_initial(self) -> dict:
        return super().get_initial()

    def poll(self, since: int = 0) -> dict:
        """Снимок состояния: журнал дельтой, агрегаты, ход скана и субтитров."""
        snapshot = super().poll(since)
        # Прогресс воркера субтитров - дешёвый снимок из памяти (без SQL):
        # окно видит ход распознавания/перевода на каждом тике.
        snapshot["subtitles"] = self._subtitles_poll()
        return snapshot

    def _close(self) -> None:
        """Закрыть Api: воркеры (включая субтитры и лица) ждёт core._close.

        Отдельного join 5 с до _closing.set() больше нет: стоп-события
        субтитров взводит общий _close, а ожидание ограничено общим сроком.
        """
        super()._close()

    def list_videos(self, request=None) -> dict:
        """Страница таблицы библиотеки (виртуализация на стороне окна)."""
        return super().list_videos(request)

    # ------------------------------------------------------------------ #
    #  Коллекции-папки (P4/M17): свои группы из видео разных площадок.
    # ------------------------------------------------------------------ #

    def collections_list(self, request=None) -> dict:
        """Коллекции со счётчиками (дерево и диалоги)."""
        return {"ok": True, "collections": repo.collection_list(self.db.conn)}

    def collection_create(self, request=None) -> dict:
        """Создать папку; имя - из запроса окна."""
        return super().collection_create(request)

    def collection_rename(self, request=None) -> dict:
        return super().collection_rename(request)

    def collection_delete(self, request=None) -> dict:
        """Удалить папку: строки видео остаются, уходят только связи."""
        return super().collection_delete(request)

    def collection_edit(self, request=None) -> dict:
        """Добавить/убрать строки: {id, add: [видео], remove: [видео]}."""
        return super().collection_edit(request)

    # ------------------------------------------------------------------ #
    #  Медиатеки (Б3/Б6): сохранённые фильтры над библиотекой.
    # ------------------------------------------------------------------ #

    def libraries_list(self, request=None) -> dict:
        """Медиатеки со счётчиками (вкладки и дерево)."""
        return super().libraries_list(request)

    def library_preview(self, request=None) -> dict:
        """Сводка фильтра до сохранения: что попадёт в медиатеку."""
        return super().library_preview(request)

    def library_create(self, request=None) -> dict:
        """Сохранить медиатеку: имя, пресет, фильтр."""
        return super().library_create(request)

    def library_edit(self, request=None) -> dict:
        """Изменить медиатеку: только присланные поля."""
        return super().library_edit(request)

    def library_delete(self, request=None) -> dict:
        """Удалить медиатеку (только сохранённый фильтр; нужен confirm)."""
        return super().library_delete(request)

    # ------------------------------------------------------------------ #
    #  Массовые операции (M17): выбранная группа ИЛИ папка целиком
    # ------------------------------------------------------------------ #

    BULK_LIMIT = repo.BULK_LIMIT  # один источник истины - лимит окна и репо не расходятся

    def _bulk_adult(self, ids: list[int]) -> dict | None:
        """Гейт 18+ для группы со строками взрослой площадки (P1/PH5).

        Тот же приём, что в add_start: отказ с adult_confirm - окно спросит
        «мне есть 18» и повторит вызов; после подтверждения legal.state()
        уже содержит дату, поэтому повтор проходит без диалога.
        """
        if legal_mod.state().get("adult_ok"):
            return None
        adult = 0
        for chunk in self._bulk_chunks(ids):
            adult += repo.count_adult(self.db.conn, chunk)
        if not adult:
            return None
        self._log(f"Массовая операция: в группе {len(ids)} строк есть "
                  f"{adult} строк взрослой площадки - нужно подтверждение 18+")
        return {"adult_confirm": True,
                "error": "Группа содержит строки взрослой площадки: "
                         "подтвердите, что вам есть 18 лет и вы несёте "
                         "ответственность за скачиваемое"}

    def bulk_download(self, request=None) -> dict:
        """«Скачать» для группы/папки ОДНИМ действием: все id разом в очередь.

        Не параллельные запросы площадке: очередь однопоточная (app.queue),
        вызов только ставит строки в queued и запускает цикл. Строки, где
        файл уже на месте, в очередь не идут - они видны в сводке как
        пропуск с причиной.
        """
        ids, error = self._bulk_selection(request)
        if error:
            return self._refused(error)
        gate = self._bulk_adult(ids)
        if gate:
            return gate
        storage_id = str(request.get("storage_id") or "").strip() or None
        storage = None
        if storage_id:
            storage, error = self._storage_or_error(storage_id)
            if error:
                return self._refused(error, ids)
        summary = self._bulk_apply(
            "Массовая выкачка", ids,
            lambda chunk: repo.bulk_enqueue(self.db.conn, chunk,
                                            storage_id=storage_id))
        if summary.get("error"):
            return summary
        self._touch()
        reasons = ", ".join(f"{why}: {n}"
                            for why, n in sorted(summary["reasons"].items()))
        self._log(f"Массовая выкачка: {summary['queued']} из {len(ids)} "
                  f"в очередь"
                  + (f" -> {storage['label']}" if storage else "")
                  + (f"; пропущено ({reasons})" if summary["skipped"] else ""))
        if summary["queued"]:
            # Человек явно попросил качать - стартуем сразу (как enqueue).
            self.dl.start()
        return {"ok": True, "total": len(ids), **summary,
                "storage_id": storage_id}

    def bulk_tags(self, request=None) -> dict:
        """Добавить/убрать локальные теги у группы (несколько тегов сразу).

        user_tags - метки человека и опора поиска; теги площадки не трогаем
        (принадлежат источнику, их перезаписывает синк). merge вместо
        замены: в группе разные строки, замена стёрла бы чужие метки.
        """
        ids, error = self._bulk_selection(request)
        if error:
            return self._refused(error)
        gate = self._bulk_adult(ids)
        if gate:
            return gate
        add = request.get("add") or []
        remove = request.get("remove") or []
        if not repo.tag_names(add) and not repo.tag_names(remove):
            return self._refused("Нужны теги: «добавить» или «убрать»", ids)
        summary = self._bulk_apply(
            "Массовые теги", ids,
            lambda chunk: repo.bulk_tags(self.db.conn, chunk,
                                         add=add, remove=remove))
        if summary.get("error"):
            return summary
        self._touch()
        self._log(f"Массовые теги: обновлено {summary['updated']} строк "
                  f"из {len(ids)}"
                  + (f", пропущено: {summary['gone']}" if summary["gone"] else ""))
        return {"ok": True, "total": len(ids), **summary}

    def bulk_rating(self, request=None) -> dict:
        """Рейтинг 1..5 для группы (0 - сбросить).

        Валидация до записи: окно присылает то, что человек выбрал звёздами,
        и 999 или «abc» должны быть отвергнуты явно, а не схлопнуты в 0.
        """
        ids, error = self._bulk_selection(request)
        if error:
            return self._refused(error)
        gate = self._bulk_adult(ids)
        if gate:
            return gate
        try:
            rating = int(request.get("rating"))
        except (TypeError, ValueError):
            return self._refused("Рейтинг - целое число от 1 до 5 (0: сбросить)",
                                 ids)
        if not 0 <= rating <= 5:
            return self._refused(f"Рейтинг вне диапазона 0..5: {rating}", ids)
        summary = self._bulk_apply(
            "Массовый рейтинг", ids,
            lambda chunk: repo.bulk_rating(self.db.conn, chunk, rating))
        if summary.get("error"):
            return summary
        self._touch()
        self._log(f"Массовый рейтинг {rating}: обновлено "
                  f"{summary['updated']} строк из {len(ids)}")
        return {"ok": True, "total": len(ids), "rating": rating, **summary}

    def bulk_collection(self, request=None) -> dict:
        """Группу в папку / из папки; папка целиком - тот же вход без ids.

        action: add | remove. remove всей папки (collection_id без ids) -
        это «очистить папку»: связи уходят, строки видео остаются.
        """
        ids, error = self._bulk_selection(request)
        if error:
            return self._refused(error)
        gate = self._bulk_adult(ids)
        if gate:
            return gate
        action = str(request.get("action") or "").strip().lower()
        if action not in ("add", "remove"):
            return self._refused("Нужно действие: add или remove", ids)
        cid = int(request.get("collection_id") or 0)
        if not cid:
            return self._refused("Не указана коллекция", ids)
        if not self.db.conn.execute(
                "SELECT id FROM collections WHERE id=?", (cid,)).fetchone():
            return self._refused("Коллекция не найдена", ids)
        summary = self._bulk_apply(
            "Массовая коллекция", ids,
            lambda chunk: repo.bulk_collection(self.db.conn, chunk, cid, action))
        if summary.get("error"):
            return summary
        self._touch()
        name = self.db.conn.execute(
            "SELECT name FROM collections WHERE id=?", (cid,)).fetchone()["name"]
        moved = summary["added"] if action == "add" else summary["removed"]
        self._log(f"Коллекция «{name}» ({action}): {moved} из {len(ids)}"
                  + (f", пропущено: {summary['gone']}" if summary["gone"] else ""))
        return {"ok": True, "total": len(ids), "action": action,
                "collection_id": cid, "collection_name": name, **summary}

    def bulk_remove_rows(self, request=None) -> dict:
        """Убрать строки из индекса; ФАЙЛЫ на диске НЕ удаляются.

        confirm=True ставит только диалог в окне - без него отказ, чтобы
        случайный вызов не вычистил библиотеку. Связи уходят каскадом по FK
        (записи об индексе), скан найдёт копии на диске заново.
        """
        ids, error = self._bulk_selection(request)
        if error:
            return self._refused(error)
        if not (request or {}).get("confirm"):
            return self._refused("Нужно явное подтверждение удаления", ids)
        gate = self._bulk_adult(ids)
        if gate:
            return gate
        summary = self._bulk_apply(
            "Массовое удаление строк", ids,
            lambda chunk: repo.bulk_delete_rows(self.db.conn, chunk))
        if summary.get("error"):
            return summary
        self._touch()
        # HLS-кеш этих строк больше не годится: дорожки, из которых он был
        # построен, убраны из индекса (файлы на диске не тронуты - кеш всё
        # равно не читается без строки).
        self._invalidate_hls(ids, "строка убрана из индекса")
        self._log(f"Убраны строки из индекса: {summary['removed']} из "
                  f"{len(ids)} (файлы на диске не тронуты)"
                  + (f", пропущено: {summary['gone']}" if summary["gone"] else ""))
        return {"ok": True, "total": len(ids), "files_kept": True, **summary}

    # ------------------------------------------------------------------ #
    #  Fallback: подкачка из СЕТИ участников (площадка недоступна).
    # ------------------------------------------------------------------ #

    def mesh_request_video(self, request=None) -> dict:
        """Запросить файл у участников сети (явное действие человека).

        Сценарий: площадка заблокирована/упала, а файл есть у людей -
        DHT-объявления и зеркала каталогов дают адреса держателей.
        Запускается только по кнопке; результат - в журнале.
        """
        return super().mesh_request_video(request)

    def platforms_list(self, request=None) -> dict:
        """Платформы для вкладок (P2): реестр + наличие контента.

        Авто-плюс-настройки: вкладка показывается для площадки со
        строками в индексе, скрытые пользователем - в settings
        tabs_hidden (список id через запятую). catalog - есть ли
        браузер карточек площадки (site_catalog); channels - есть ли
        там «новое от каналов» (ленты RSS, только YouTube). Флаг adult
        включает гейт 18+.
        """
        return super().platforms_list(request)

    # ------------------------------------------------------------------ #
    #  Каталог площадок (site-like browsing). Имена «site_*»: mesh-зеркало
    #  индекса уже занимает catalog_* (B3, диалог «Участники»).
    # ------------------------------------------------------------------ #

    def site_catalog(self, request=None) -> dict:
        """Список карточек площадки (тренды/поиск/каналы), без скачивания.

        Прогон всего листа идёт воркером: API окна не стоит, загрузка видна
        по progress (channels - «канал 3 из 10», страницы - анимированная
        полоса), карточки приходят частями, отмена сохраняет собранное.
        Свежий полный кэш отдаётся сразу, без воркера.
        restart=True перехватывает текущую загрузку: смена режима или поиска
        не ждёт старого прогона и не подмешивает его карточки в новый список.
        """
        return super().site_catalog(request)

    def site_catalog_status(self, request=None) -> dict:
        """Ход прогона: карточки, progress (done/total/cards), stage,
        ключ прогона (platform/mode/query) и ошибка по kind."""
        return super().site_catalog_status(request)

    def site_catalog_cancel(self, request=None) -> dict:
        """Отменить загрузку каталога (собранные карточки остаются)."""
        return super().site_catalog_cancel(request)

    def site_catalog_more(self, request=None) -> dict:
        """Следующая страница каталога (infinite scroll)."""
        return super().site_catalog_more(request)

    def site_catalog_channels(self, request=None) -> dict:
        """Каналы человека для чипсов каталога (P3): кто добавлен/сохранял.

        Список по последнему синку: первые - самые «свежие» каналы; чипс
        даёт режим «channel» (страница загрузок канала) и RSS-режим
        «channels» (новое от всех сразу, с датами).
        """
        return super().site_catalog_channels(request)

    def site_catalog_clear(self, request=None) -> dict:
        """Сброс кэша карточек (одной площадки или всех)."""
        return super().site_catalog_clear(request)

    def tags_popular(self, request=None) -> dict:
        """Теги площадки счётчиками - чипсы фильтра (PH3, вкладка 18+)."""
        return super().tags_popular(request)

    def get_video(self, video_id) -> dict | None:
        """Карточка видео: колонки + файлы + плейлисты + raw_json."""
        return super().get_video(video_id)

    # ------------------------------------------------------------------ #
    #  SV-C S1: доступ по HTTPS (docs/SERVER-CLIENT.md §3, §7)
    # ------------------------------------------------------------------ #

    # ------------------------------------------------------------------ #
    #  SV-C S6: экспозиция, согласие и привязка (docs/SERVER-CLIENT.md §5, §7)
    # ------------------------------------------------------------------ #

    def serve_state(self, request=None) -> dict:
        """Что открыто наружу: режим, адрес, согласие, ключи и коды привязки.

        Право `server_config`: снимок показывает метки ключей и скоупы, но ни
        значений токенов, ни значений кодов привязки (их отдаёт только окно).
        Отказ выбора режима (`problem`) читается подписью bind.resolve:
        «согласия нет», «адрес не найден», «allowlist битый» - не молчание.
        """
        return super().serve_state(request)

    def serve_pair_begin(self, request=None) -> dict:
        """Одноразовый код привязки показывает только человек у сервера (§5).

        Значение кода - право, которое человек показывает ОДНОму клиенту,
        поэтому с чужого адреса по HTTP оно не отдаётся: клиент с
        `server_config`, читающий код, привязал бы себе ключ сам. «У сервера»
        с переложением запуска 09.11.2026: процесс сервера (dev-запуск окна,
        headless вызов) или HTTP с loopback этой машины и правом
        `server_config` - карточка «Доступ по HTTPS» локального Flutter-окна
        строится на волне W3. Причина отказа названа подписью, а не молчанием
        или пустым кодом.
        """
        return super().serve_pair_begin(request)

    def serve_pair_status(self, request=None) -> dict:
        """Сколько кодов привязки активно и сколько было неверных попыток.

        Значений кодов здесь нет: активный код и срок чтения, а код показывает
        окно (`serve_pair_begin`). Перебор ограничен: attempts - сумма по всем
        адресам, сами адреса в снимок не уходят.
        """
        return super().serve_pair_status(request)

    def serve_token_revoke(self, request=None) -> dict:
        """Отозвать ключ доступа по его метке-id (не по значению токена)."""
        return super().serve_token_revoke(request)

    def serve_consent_accept(self, request=None) -> dict:
        """Согласие «что уходит наружу» принимает человек у сервера (§7).

        С чужого адреса по HTTP отказано с причиной: удалённый клиент с
        `server_config` не должен решать, что отдаётся наружу с этого
        компьютера. «У сервера» - процесс сервера или loopback с
        `server_config` (карточка доступа локального окна - волна W3).
        Диалог называет список передаваемого; при отказе настройка
        возвращается в «не принято» и слушатель остаётся на loopback.
        """
        return super().serve_consent_accept(request)

    # ------------------------------------------------------------------ #
    #  B4: mDNS-объявление и поиск участников в LAN
    # ------------------------------------------------------------------ #

    # ------------------------------------------------------------------ #
    #  1.4: health-check устройств (тихий TLS-probe, 5 мин ± джиттер)
    # ------------------------------------------------------------------ #

    def save_setting(self, pair=None) -> dict:
        """Значение из карточки настроек: {key, value} -> свежие настройки."""
        return super().save_setting(pair)

    # ------------------------------------------------------------------ #
    #  Переиндексация
    # ------------------------------------------------------------------ #

    def start_scan(self) -> dict:
        """Запустить скан всех хранилищ в фоне (кнопка «Переиндексировать»)."""
        return super().start_scan()

    def stop_scan(self) -> dict:
        """Попросить скан остановиться: закончит текущий файл и выйдет."""
        return super().stop_scan()

    # ------------------------------------------------------------------ #
    #  Сверка: дубликаты и вероятные переезды
    # ------------------------------------------------------------------ #

    def duplicates(self) -> dict:
        """Группы видео с несколькими живыми копиями (полный список)."""
        return super().duplicates()

    def dedupe_resolve(self, request=None) -> dict:
        """«Оставить выбранную копию»: удалить остальные с диска.

        Работает и для «возможного переезда»: там оставляют новый файл.
        """
        request = request or {}
        try:
            video_id = int(request.get("video_id"))
            keep_file_id = int(request.get("keep_file_id") or 0)
        except (TypeError, ValueError, KeyError):
            return {"error": "Не выбран файл, который оставить"}
        if not keep_file_id and request.get("keep_path"):
            # Для «возможного переезда» у UI есть путь нового файла,
            # а его id - только в базе.
            row = self.db.conn.execute(
                "SELECT id FROM files WHERE path=? AND kind='video'",
                (str(request["keep_path"]),)).fetchone()
            if not row:
                return {"error": "Файл-кандидат не найден в индексе"}
            keep_file_id = int(row["id"])
            if row:
                keep_file_id = int(row["id"])
        if not keep_file_id:
            return {"error": "Не выбран файл, который оставить"}
        result = repo.resolve_duplicates(self.db.conn, video_id, keep_file_id)
        if result.get("error"):
            return result
        self._touch()
        # Оставленная копия может быть не тем файлом, из которого кеш строился
        # (и остальные файлы удалены с диска): сброс честнее «кеш совпал».
        self._invalidate_hls([video_id], "дубликаты убраны с диска")
        self._log("Дубликаты: оставлена копия {kept} ({title}), удалено файлов "
                  "{n}".format(kept=result["kept"],
                               title=result.get("title") or "?",
                               n=len(result["removed"])))
        for error in result.get("errors") or []:
            self._log("Не удалилось: " + error)
        return result

    def rebind_file(self, request=None) -> dict:
        """Привязать неопознанный файл к видео из библиотеки вручную."""
        request = request or {}
        try:
            file_id = int(request.get("file_id"))
            video_id = int(request.get("video_id"))
        except (TypeError, ValueError, KeyError):
            return {"error": "Не выбран файл или видео"}
        old_owner = self.db.conn.execute(
            "SELECT video_id FROM files WHERE id=?", (file_id,)).fetchone()
        result = repo.rebind_file(self.db.conn, file_id, video_id)
        if result.get("error"):
            return result
        self._touch()
        # Файл дорожки переехал между строками: кеш старого видео построен из
        # файла, который теперь не его, а у нового видео дорожка другая.
        self._invalidate_hls([video_id] + ([int(old_owner["video_id"])]
                                           if old_owner else []),
                             "файл перепривязан")
        self._log(f"Файл привязан вручную к «{result['title']}»")
        return result

    # ------------------------------------------------------------------ #
    #  Добавление источника: A индексация -> B диалог -> C создание -> D итог
    # ------------------------------------------------------------------ #

    # Стадии фазы C: порядок продикован внешними ключами (у видео есть
    # channel_id, у связи есть video_id), поэтому авторы раньше видео.
    STAGES = (("playlist", "Плейлист"), ("channels", "Авторы"),
              ("videos", "Видео"), ("links", "Связи"))
    PICKER_LIMIT = 300  # сколько строк отдаём в пикер ручного выбора

    def add_start(self, request=None) -> dict:
        """Фаза A: снять снапшот с площадки и посчитать план (БД не трогаем).

        auto=True - карточка каталога: одиночное видео добавляется без
        диалога «Добавить источник» (план из одной записи ничего не решает),
        поэтому фаза confirm не показывается и запись идёт сразу. Для
        плейлиста/канала auto игнорируется: там план надо показать.
        Одиночное видео в режиме «Частичная» трактуется как «Полная» -
        пикер на один элемент это просто лишний экран.
        """
        return super().add_start(request)

    def add_confirm(self, request=None) -> dict:
        """Фаза C: пользователь подтвердил план - пишем в БД одной транзакцией."""
        return super().add_confirm(request)

    def add_close(self) -> dict:
        """Отмена/закрытие по текущей фазе.

        Фаза A - сетевая: поднимаем флаг, воркер уйдёт между чанками.
        Фаза C - транзакционная: флаг роняет исключение внутри стадии,
        with conn откатывает всё до последней строки.
        """
        return super().add_close()

    def enqueue(self, request=None) -> dict:
        """«Загрузить выбранные»: id строк (+куда) -> статус queued."""
        return super().enqueue(request)

    # ------------------------------------------------------------------ #
    #  Хранилища
    # ------------------------------------------------------------------ #

    def storages_list(self) -> dict:
        """Список хранилищ + выбранное по умолчанию."""
        return super().storages_list()

    def storage_add(self, request=None) -> dict:
        """Добавить папку-хранилище (путь приходит из системного диалога)."""
        return super().storage_add(request)

    def storage_set_path(self, request=None) -> dict:
        """Переезд корня: новый путь вместо старого, файлы перепривязываются."""
        return super().storage_set_path(request)

    def storage_preview_detach(self, request=None) -> dict:
        """Сколько будет забыто - для диалога подтверждения."""
        return super().storage_preview_detach(request)

    def storage_detach(self, request=None) -> dict:
        """Отвязать папку: keep_trace=1 оставить след для быстрого возврата."""
        return super().storage_detach(request)

    def storage_forget(self, request=None) -> dict:
        """Убрать след отвязанной папки совсем."""
        return super().storage_forget(request)

    def storage_restore(self, request=None) -> dict:
        """Вернуть отвязанную папку (файлы вернёт следующий скан)."""
        return super().storage_restore(request)

    def storage_enable(self, request=None) -> dict:
        """Временно выключить/включить сканирование хранилища."""
        return super().storage_enable(request)

    def storage_set_default(self, request=None) -> dict:
        """Глобальное хранилище, предвыбранное при загрузке."""
        return super().storage_set_default(request)

    def storage_check(self) -> dict:
        """Перепроверить доступность всех хранилищ (в фоне: сеть виснет)."""
        return super().storage_check()

    # ------------------------------------------------------------------ #
    #  Перенос между хранилищами (M8)
    # ------------------------------------------------------------------ #

    def migrate_preview(self, request=None) -> dict:
        """Превью: сколько пойдёт, что конфликтует, чего уже нет."""
        return super().migrate_preview(request)

    def migrate_start(self, request=None) -> dict:
        """Начать перенос: план пересчитывается на месте старта."""
        return super().migrate_start(request)

    def migrate_stop(self) -> dict:
        """Прервать перенос: скопированное остаётся, источник цел."""
        return super().migrate_stop()

    def _migrate_worker(self, plan: dict, target: dict) -> None:
        def progress(bytes_done, total_bytes, files_done, total_files, path):
            with self._lock:
                self._migrate.update(
                    bytes_done=bytes_done, bytes_total=total_bytes,
                    done=files_done, total=total_files, current=path)
                self._status = (f"Перенос {files_done}/{total_files}")

        try:
            result = migrate_mod.move_files(self.db.conn, plan, target,
                                            stop=self._migrate_stop,
                                            progress=progress)
            summary = (f"Перенесено {result['done']} из {result['total']} "
                       f"({human_size(result['bytes'])})")
            if result["errors"]:
                summary += f", замечаний: {len(result['errors'])}"
            if result["skipped_conflicts"]:
                summary += f", конфликтов пропущено: {result['skipped_conflicts']}"
            self._log(summary)
            for error in result["errors"][:5]:
                self._log("Перенос: " + error)
        except migrate_mod.MigrateCancelled:
            summary = "Перенос остановлен - уже перенесённое осталось в цели"
            self._log(summary)
            result = None
        except Exception as exc:  # noqa: BLE001 - фон не должен молча умереть
            summary = f"Ошибка переноса: {exc}"
            self._log(summary)
            result = None
        finally:
            # Часть файлов переехала даже при остановке посреди переноса: кеш
            # строк из плана сбрасывается во всех случаях (перекладка
            # восстановится по новой сигнатуре при запросе клиента).
            self._invalidate_hls([item.get("video_id")
                                  for item in (plan.get("files") or [])],
                                 "файлы перенесены в другое хранилище")
            with self._lock:
                self._migrate["running"] = False
                self._migrate["summary"] = summary
                self._migrate["current"] = ""
                self._release_heavy("migrate")
                self._status = "Готово"
                self._heavy_at = 0.0

    # ------------------------------------------------------------------ #
    #  Переупаковка по шаблону (M9)
    # ------------------------------------------------------------------ #

    def repack_preview(self, request=None) -> dict:
        """Превью: сколько переименуется, что конфликтует, что нельзя."""
        return super().repack_preview(request)

    def repack_start(self, request=None) -> dict:
        """Начать переупаковку: план пересчитывается на старте."""
        return super().repack_start(request)

    def repack_stop(self) -> dict:
        """Прервать: уже переименованное остаётся, строки везде валидны."""
        return super().repack_stop()

    def _repack_worker(self, plan: dict) -> None:
        def progress(done, total, current):
            with self._lock:
                self._repack.update(done=done, total=total, current=current)
                self._status = f"Переупаковка {done}/{total}"

        try:
            result = repack_mod.apply_repack(self.db.conn, plan,
                                             stop=self._repack_stop,
                                             progress=progress)
            summary = f"Переименовано {result['renamed']} из {result['total']}"
            if result["dirs_removed"]:
                summary += f", удалено пустых папок {result['dirs_removed']}"
            if result["errors"]:
                summary += f", не получилось {len(result['errors'])}"
            self._log(summary)
            for error in result["errors"][:5]:
                self._log("Переупаковка: " + error)
            self._finish_repack(summary, result.get("errors") or [])
        except repack_mod.RepackCancelled:
            self._finish_repack("Переупаковка остановлена - уже "
                                "переименованное осталось", [])
        except Exception as exc:  # noqa: BLE001 - фон не должен молча умереть
            self._log(f"Переупаковка упала: {exc}")
            self._finish_repack(f"Ошибка: {exc}", [str(exc)])
        # Файлы переименованы (и при остановке посреди списка тоже): путь
        # дорожки изменился, кеш этих строк больше не читается по старой
        # сигнатуре - сбрасываем, перекладка восстановится по запросу.
        self._invalidate_hls([item.get("video_id")
                              for item in (plan.get("items") or [])],
                             "файлы переупакованы по шаблону")

    # ------------------------------------------------------------------ #
    #  Локальные пометки: теги, рейтинг, заметки, «просмотрено»
    # ------------------------------------------------------------------ #

    def save_fields(self, request=None) -> dict:
        """Записать пользовательские поля у одной строки или группы.

        Только whitelist (repo.save_fields): статус, хранилище и
        метаданные площадки отсюда изменить нельзя.
        """
        request = request or {}
        try:
            ids = [int(v) for v in request.get("ids") or []]
        except (TypeError, ValueError):
            return {"error": "Не выбрано видео"}
        if not ids:
            return {"error": "Не выбрано видео"}
        fields = request.get("fields") or {}
        try:
            updated = repo.save_fields(self.db.conn, ids, fields)
        except Exception as exc:  # noqa: BLE001
            self._log(f"Пометка не записалась: {exc}")
            return {"error": f"Не удалось записать: {exc}"}
        self._heavy_at = 0.0
        if len(ids) == 1:
            self._log("Пометка: " + ", ".join(f"{k}={v!r}"
                                              for k, v in fields.items()))
        else:
            self._log(f"Пометка для {len(ids)} строк: обновлено {updated}")
        return {"ok": True, "updated": updated}

    def get_thumb(self, request=None) -> dict:
        """Одна обложка как data-URI (для карточки видео)."""
        try:
            video_id = int((request or {}).get("id") or 0)
        except (TypeError, ValueError):
            return {"ok": False, "reason": "нет видео"}
        row = self.db.conn.execute(
            """SELECT path FROM files
                WHERE video_id=? AND kind='thumbnail' AND missing=0
                ORDER BY id LIMIT 1""", (video_id,)).fetchone()
        if not row:
            return {"ok": False, "reason": "обложка не скачана"}
        data = _thumb_data_uri_cached(self._thumb_cache, row["path"])
        if data is None:
            return {"ok": False,
                    "reason": "не прочиталась или слишком большая"}
        return {"ok": True, "data": data}

    def get_channel_avatar(self, request=None) -> dict:
        """Аватар канала как data-URI (для дерева библиотеки).

        Файл в профиле уже есть - читаем. URL в raw_json канала новый
        (отличается от source_url текущей версии истории) или файла ещё
        нет - скачиваем один раз в рабочем потоке сервера. Новая картинка
        ложится отдельным файлом с sha8 в имени: старый файл не
        перезаписывается, в avatar_history появляется версия, is_current
        переключается на неё. Отказ сети назван, а не пустой.
        """
        try:
            channel_id = int((request or {}).get("channel_id") or 0)
        except (TypeError, ValueError):
            return {"ok": False, "reason": "нет канала"}
        row = self.db.conn.execute(
            "SELECT avatar_path, raw_json FROM channels WHERE id=?",
            (channel_id,)).fetchone()
        if not row:
            return {"ok": False, "reason": "канал не найден"}
        current = self.db.conn.execute(
            """SELECT path, source_url FROM avatar_history
                WHERE subject_kind='channel' AND subject_id=? AND is_current=1
             ORDER BY captured_at DESC, id DESC LIMIT 1""",
            (channel_id,)).fetchone()
        name = row["avatar_path"] or (current["path"] if current else None)
        # Указатель мог отстать/протухнуть: текущая версия истории - тоже
        # кандидат, если файла по указателю уже нет.
        if name and current and not avatars.avatar_path(name).is_file():
            name = current["path"]
        have_file = bool(name) and avatars.avatar_path(name).is_file()
        url = avatars.url_from_raw(row["raw_json"])
        known_url = current["source_url"] if current else None
        # Файла нет (потерян/указатель протух) - качаем заново, даже если
        # URL тот же: иначе пропавший аватар остался бы пропавшим навсегда.
        if url and (not have_file or url != known_url):
            body = avatars.fetch(url)
            stored = avatars.store_version(f"channel_{channel_id}", body) \
                if body else None
            if stored:
                name, digest = stored
                repo.record_avatar(self.db.conn, "channel", channel_id,
                                   name, source_url=url, sha256=digest)
                self.db.conn.execute(
                    "UPDATE channels SET avatar_path=? WHERE id=?",
                    (name, channel_id))
        if not name:
            return {"ok": False, "reason": "аватар не скачан"}
        data = _thumb_data_uri(str(avatars.avatar_path(name)))
        if data is None:
            return {"ok": False,
                    "reason": "аватар не прочитался или слишком большой"}
        return {"ok": True, "data": data}

    def get_avatar_history(self, request=None) -> dict:
        """История аватарок: обложки видео или аватары канала как data-URI.

        Не больше AVATAR_HISTORY_LIMIT самых свежих версий. Битый или
        пропавший файл версии пропускается: одна испорченная картинка не
        прячет остальную историю. Пустая история названа, а не отдана
        пустым списком без объяснения.
        """
        request = request or {}
        kind = str(request.get("kind") or "")
        try:
            subject_id = int(request.get("id") or 0)
        except (TypeError, ValueError):
            subject_id = 0
        if kind not in repo.AVATAR_KINDS:
            return {"ok": False, "reason": "неизвестный вид истории"}
        if subject_id <= 0:
            return {"ok": False, "reason": "нет id"}
        rows = repo.avatar_history(self.db.conn, kind, subject_id)
        if not rows:
            return {"ok": False, "reason": "история пуста"}
        items = []
        for row in rows[:AVATAR_HISTORY_LIMIT]:
            path = row["path"]
            if kind == "channel" and not os.path.isabs(path):
                path = str(avatars.avatar_path(path))
            data = _thumb_data_uri(path)
            if data is None:
                continue
            items.append({"captured_at": row["captured_at"],
                          "source_url": row["source_url"],
                          "data": data})
        return {"ok": True, "items": items}

    def get_thumbs(self, request=None) -> dict:
        """Пачка обложек для плиток: {"thumbs": {video_id: data-URI}}.

        Один вызов моста вместо десятков: плитка просит превью, только
        когда попадает на экран (IntersectionObserver), но таких плиток
        всё равно много. id сверх лимита отклоняем честно - пусть UI
        дробит сам; битые и пропавшие файлы молча не попадают в ответ,
        плитка покажет заглушку.
        """
        request = request or {}
        try:
            ids = [int(v) for v in request.get("ids") or []]
        except (TypeError, ValueError):
            return {"error": "некорректный список id"}
        # dedupe с сохранением порядка, нули и мусор в сторону
        ids = [video_id for video_id in dict.fromkeys(ids) if video_id > 0]
        if not ids:
            return {"thumbs": {}}
        if len(ids) > THUMB_BATCH_LIMIT:
            return {"error": f"слишком много id за раз: {len(ids)} "
                             f"(максимум {THUMB_BATCH_LIMIT})"}
        best: dict[int, str] = {}
        for chunk_start in range(0, len(ids), 400):
            chunk = ids[chunk_start:chunk_start + 400]
            marks = ",".join("?" * len(chunk))
            for row in self.db.conn.execute(
                    f"""SELECT video_id, path FROM files
                         WHERE kind='thumbnail' AND missing=0
                           AND video_id IN ({marks})
                         ORDER BY video_id, id""", chunk):
                # у видео бывает несколько обложек - берём первую по id
                best.setdefault(row["video_id"], row["path"])
        thumbs = {}
        for video_id, path in best.items():
            data = _thumb_data_uri_cached(self._thumb_cache, path)
            if data:
                thumbs[str(video_id)] = data
        return {"thumbs": thumbs}

    # ------------------------------------------------------------------ #
    #  Лица (Ф6): люди, кропы, ручные правки и пересборка групп
    # ------------------------------------------------------------------ #

    def faces_status(self) -> dict:
        """Состояние лицевого домена: модели, ffmpeg, счётчики, прогон."""
        return super().faces_status()

    def faces_enable(self, request=None) -> dict:
        """Включить распознавание лиц: машина сервера + явное согласие."""
        return super().faces_enable(request)

    def faces_disable(self, request=None) -> dict:
        """Выключить распознавание лиц, не удаляя данные и согласие."""
        return super().faces_disable(request)

    def people_list(self, request=None) -> dict:
        """Люди с числом лиц и флагом взрослости."""
        return super().people_list(request)

    def person_get(self, request=None) -> dict:
        """Карточка человека и его лица (без путей файлов)."""
        return super().person_get(request)

    def get_face_thumbs(self, request=None) -> dict:
        """Пачка кропов лиц как data-URI (лимит как у get_thumbs)."""
        return super().get_face_thumbs(request)

    def person_rename(self, request=None) -> dict:
        """Назвать человека (пустое имя - снова безымянный)."""
        return super().person_rename(request)

    def person_hide(self, request=None) -> dict:
        """Скрыть/показать человека в списках."""
        return super().person_hide(request)

    def face_assign(self, request=None) -> dict:
        """Привязать лицо к человеку вручную."""
        return super().face_assign(request)

    def face_unassign(self, request=None) -> dict:
        """Вернуть лицо в авто-пул."""
        return super().face_unassign(request)

    def faces_recluster(self, request=None) -> dict:
        """Пересобрать группы лиц (mode: rebuild|cluster)."""
        return super().faces_recluster(request)

    def person_merge(self, request=None) -> dict:
        """Слить человека source в target."""
        return super().person_merge(request)

    def person_split(self, request=None) -> dict:
        """Отделить лица от человека."""
        return super().person_split(request)

    def person_delete(self, request=None) -> dict:
        """Удалить человека; лица возвращаются в авто-пул."""
        return super().person_delete(request)

    def faces_wipe_all(self, request=None) -> dict:
        """Стереть все лицевые данные (нужен ввод-подтверждение)."""
        return super().faces_wipe_all(request)

    def faces_models_start(self, request=None) -> dict:
        """Скачать и поставить веса моделей лиц по кнопке."""
        return super().faces_models_start(request)

    def faces_models_stop(self, request=None) -> dict:
        """Отменить установку моделей лиц."""
        return super().faces_models_stop(request)

    # ------------------------------------------------------------------ #
    #  Субтитры (S3): распознавание, перевод, модели и удаление дорожек
    # ------------------------------------------------------------------ #

    def subtitles_status(self, request=None) -> dict:
        """Состояние субтитров: ffmpeg, модели, прогон, прогресс, счётчики."""
        return super().subtitles_status(request)

    def subtitle_generate_start(self, request=None) -> dict:
        """Распознавание речи: видео -> VTT-сайдкар в фоне."""
        return super().subtitle_generate_start(request)

    def subtitle_generate_stop(self, request=None) -> dict:
        """Остановить распознавание речи."""
        return super().subtitle_generate_stop(request)

    def subtitle_translate_start(self, request=None) -> dict:
        """Перевод дорожек по cue с сохранением таймингов."""
        return super().subtitle_translate_start(request)

    def subtitle_translate_stop(self, request=None) -> dict:
        """Остановить перевод субтитров."""
        return super().subtitle_translate_stop(request)

    def subtitle_delete(self, request=None) -> dict:
        """Удалить дорожки субтитров: строки индекса и файлы."""
        return super().subtitle_delete(request)

    def subtitle_models_start(self, request=None) -> dict:
        """Модели субтитров: честный отказ, пока они не построены."""
        return super().subtitle_models_start(request)

    def subtitle_models_stop(self, request=None) -> dict:
        """Остановка моделей субтитров: в этом шаге нечего останавливать."""
        return super().subtitle_models_stop(request)

    # ------------------------------------------------------------------ #
    #  Открыть локально: системный плеер и проводник
    # ------------------------------------------------------------------ #

    # ------------------------------------------------------------------ #
    #  Проверка целостности (сверка файлов с хешем в индексе)
    # ------------------------------------------------------------------ #

    def verify_start(self, request=None) -> dict:
        """Сверить выбранные (или текущую область) файлы с их хешами."""
        return super().verify_start(request)

    def verify_stop(self) -> dict:
        return super().verify_stop()

    def repair_broken(self) -> dict:
        """Поставить битые в очередь: файлы будут скачаны заново.

        Ключевой момент: yt-dlp счёл бы их уже скачанными, поэтому строке
        заранее пишется причина с префиксом CHECKSUM_PREFIX - по ней
        очередь включает перезапись.
        """
        return super().repair_broken()

    # ------------------------------------------------------------------ #
    #  Обновление метаданных: «подтянуть актуальные данные по площадке»
    # ------------------------------------------------------------------ #

    def refresh_meta_start(self, request=None) -> dict:
        """Обойти все площадочные видео полным запросом и освежить строки.

        Это кнопка «обновить данные у уже скачанного»: файлы не трогаются,
        меняются только колонки (лайки, комменты, даты, обложки) и
        synced_at. Плоский синк таких полей не приносит - здесь приходят.
        """
        return super().refresh_meta_start(request)

    def refresh_meta_stop(self) -> dict:
        """Остановить обход: уже освежённые строки остаются."""
        return super().refresh_meta_stop()

    # ------------------------------------------------------------------ #
    #  Mesh: запрос видео у участников (кнопка в карточке)
    # ------------------------------------------------------------------ #

    def mesh_fetch_video(self, request=None) -> dict:
        """Восстановить файл у участников - путь восстановления из карточки.

        Та же честная механика, что в очереди (mesh.fetch.restore): манифесты
        -> стоп-лист/эталон -> перенос -> sha256 -> структура -> провенанс.
        """
        return super().mesh_fetch_video(request)

    def mesh_fetch_stop(self) -> dict:
        """Остановить идущий запрос (перенос проверяет stop на чанках)."""
        return super().mesh_fetch_stop()

    def mesh_reject(self, request=None) -> dict:
        """«Файл оказался не тем»: стоп-лист + удаление негодной копии.

        Один клик из карточки (с подтверждением - там же): хеш уходит в
        стоп-лист, ключ-носитель запоминается как нарушитель (репутация),
        сам файл удаляется с диска, строка files остаётся с missing=1
        (хеш - для истории), статус становится «упавшее» - «Повторить
        упавшие» пойдёт с площадки, а не с участников.
        """
        return super().mesh_reject(request)

    def relay_cancel(self, request=None) -> dict:
        """«Отклонить» relay-запрос: снять строку с очереди и записать declined.

        Снимается только relay-строка (по журналу), отказ называет причину.
        """
        return super().relay_cancel(request)

    def relay_journal(self, request=None) -> dict:
        """Журнал relay: последние решения - выдачи, отказы, квоты."""
        return super().relay_journal(request)

    # ------------------------------------------------------------------ #
    #  B1: профиль участника и поиск по нику (каталог имён DHT)
    # ------------------------------------------------------------------ #

    def peer_profile(self, request=None) -> dict:
        """Мой профиль для диалога «Участники» (+ статус для диагностики).

        Ключ идентичности создаётся здесь при первом открытии (а не при
        каждом старте окна): участнику, который никогда не включал mesh,
        файл ключа не нужен.
        """
        return super().peer_profile(request)

    def nick_search(self, request=None) -> dict:
        """Поиск участников по нику: каталог имён в DHT (B1).

        Точное совпадение без регистра - DHT не умеет частичных
        запросов (UI об этом пишет). Сеть отдаёт АДРЕСА; личность
        каждого адресата устанавливается здесь же - быстрым открытием
        TLS-канала (аттестация ключа, без пинов и без запросов видео):
        в результатах приходят отпечаток и метка «ключ запомнен».
        Коллизии (одни ник у разных ключей) - честно списком.
        """
        return super().nick_search(request)

    def nick_probe(self, request=None) -> dict:
        """Проверить адрес кандидата: TLS-канал + аттестация ключа (B1).

        Ничего не качаем и id не отправляем: проверка в connect идёт до
        первого байта. Если ключа адресата раньше не было - первый
        контакт запомнит его (TOFU, mesh_pins.json). Полная сверка «12
        словами» - этап B2.
        """
        return super().nick_probe(request)

    def trust_op(self, request=None) -> dict:
        """Операции над устройством: verify / revoke / restore / label / forget.

        «Подтвердить» - решение ЧЕЛОВЕКА после сверки отпечатка (при
        личном общении или по видеосвязи): программа личность не
        доказывает, она фиксирует решение и держит барьер в mesh.fetch
        (отзыв отсекает манифесты и файлы устройства, включая будущие).
        """
        return super().trust_op(request)

    # ------------------------------------------------------------------ #
    #  1.1: SAS-верификация «12 слов» (B2+S)
    # ------------------------------------------------------------------ #

    def trust_sas_begin(self, request=None) -> dict:
        """Начать SAS-сверку: вернуть показ выбранного формата.

        method выбирает инициатор (words/emoji/icons/digits); показ
        бывает строкой (digits), списком (words/emoji) или списком SVG
        (icons) - UI рисует что пришло. Пин не пишется: устройство
        подтверждается только после сверки человеком (trust_sas_confirm).
        """
        return super().trust_sas_begin(request)

    def trust_sas_confirm(self, request=None) -> dict:
        """Человек подтвердил совпадение слов - устройство verified."""
        return super().trust_sas_confirm(request)

    # ------------------------------------------------------------------ #
    #  LEG: юридические согласия (ACCEPTABLE_USE, права на файл)
    # ------------------------------------------------------------------ #

    def legal_state(self, request=None) -> dict:
        """Факты согласий человека (LEG-1/LEG-3): принимались ли правила
        и предупреждение о передаче файлов другим лицам."""
        return super().legal_state(request)

    def legal_accept(self, request=None) -> dict:
        """Зафиксировать согласие: человек явно нажал «Принять».

        Факт (когда) пишется отдельно от настроек (app.legal): юридическая
        рамка требует датированного согласия, а не молчаливого.
        """
        request = request or {}
        data = legal_mod.accept(aup=bool(request.get("aup")),
                                first_send=bool(request.get("first_send")),
                                adult=bool(request.get("adult")))
        if request.get("aup"):
            self._log("Правила использования (docs/ACCEPTABLE_USE.md) "
                      "приняты")
        if request.get("adult"):
            self._log("Подтверждено: пользователю есть 18 "
                      "(возрастные площадки разрешены)")
        if request.get("first_send"):
            self._log("Предупреждение о передаче принято: файлы уходят "
                      "другим лицам - только в рамках ваших прав")
        return {"ok": True, **data}

    # ------------------------------------------------------------------ #
    #  M15: темы/шрифт, второй язык и вкладка взрослой площадки
    # ------------------------------------------------------------------ #

    def theme_list(self, request=None) -> dict:
        """Темы и шрифт для окна и карточки: реестр из app/themes.py.

        current - годная тема (битое значение настройки -> дефолт), vars -
        её CSS-переменные (значения те же, что в ui_src/app.css: блок
        body[data-theme="<id>") сверяет с реестром тест), font_px - базовый
        размер с учётом множителя, row_h - высота строки списка (тот же
        расчёт, что --row-h в CSS).
        """
        return super().theme_list(request)

    def theme_set(self, value=None) -> dict:
        """Сменить тему (значение из карточки/списка тем).

        Битое значение возвращается дефолтной темой (themes.normalize): окно
        не остаётся на «серой палитре». Палитра - CSS-переменные, новых
        зависимостей и скачивания шрифтов здесь нет.
        """
        return super().theme_set(value)

    def font_set(self, request=None) -> dict:
        """Размер, множитель и семейство шрифта - одним вызовом.

        Значения проверяются границами поля (themes.normalize_*): битое
        значение возвращается дефолтом, подпись окна не «ломается».
        Стеки - только системные: скачивания шрифтов нет.
        """
        return super().font_set(request)

    def language_list(self, request=None) -> dict:
        """Доступные языки интерфейса и текущий (app/i18n.py)."""
        return super().language_list(request)

    def language_set(self, value=None) -> dict:
        """Сменить язык интерфейса: подписи приходят из того же словаря.

        Русский - по умолчанию; непокрытые словарём подписи остаются
        русскими (UI держит русскую строку как fallback).
        """
        return super().language_set(value)

    def ui_texts(self, request=None) -> dict:
        """Подписи текущего языка, перевод полей карточки и разделы.

        Для русского labels и sections пустые: карточка рисуется подписями
        из settings_schema (русскими), а UI подставляет свои русские
        строки из разметки - ничего не «переписывается» на русском.

        request.language - ПРОЧЕСТЬ подписи на другом языке, не меняя
        настройку: HTTP-клиент держит язык локально (§8), и иначе клиент
        менял бы вид окна сервера. Битое значение возвращается русским
        (app/i18n.py:normalize), как и на настройке языка.
        """
        return super().ui_texts(request)

    def adult_tab(self, request=None) -> dict:
        """Доступ к вкладке взрослой площадки (M15) - только для UI.

        Вкладка видна ТОЛЬКО при обоих условиях: факт «мне есть 18»
        (app/legal.py, фиксируется датой согласия) И включённый флаг
        настройки. Флаг сам по себе доступа не даёт. Здесь нет ни имени
        площадки, ни её доменов: подпись нейтральная. Гейты 18+
        (add_start, массовые операции, каталог площадки) от этого не
        меняются - метод только сообщает, что рисовать в вкладках.
        """
        return super().adult_tab(request)

    def adult_tab_show(self, request=None) -> dict:
        """Разрешить вкладку взрослой площадки (флаг настройки).

        Без подтверждения 18+ - отказ: флаг не обходит и не ослабляет
        возрастные гейты. Подтверждение остаётся фактом человека
        (app/legal.py), а не «молчаливой» настройкой.
        """
        return super().adult_tab_show(request)

    def adult_tab_hide(self, request=None) -> dict:
        """Скрыть вкладку взрослой площадки (флаг выключается).

        Подтверждение 18+ при этом НЕ снимается: это про видимость
        вкладки, а не про согласие; возрастные гейты остаются.
        """
        return super().adult_tab_hide(request)

    # ------------------------------------------------------------------ #
    #  Этап 1: диагностика устройства (doctor, 1.5)
    # ------------------------------------------------------------------ #

    def device_doctor(self, request=None) -> dict:
        """Диагностика устройства за один прогон (1.5): ключ/адрес/канал.

        Только чтение и ОДИН TLS-probe (pin=False): статус доверия,
        отвечает ли канал и с каким ключом, что видит DHT и сколько
        строк каталога устройства в зеркале. Файлы и состояния не
        меняются - чисто диагностика для человека.
        """
        return super().device_doctor(request)

    # ------------------------------------------------------------------ #
    #  B3: зеркало каталогов участников (синхронизация индекса)
    # ------------------------------------------------------------------ #

    def catalog_refresh(self, request=None) -> dict:
        """Обновить зеркала каталогов у участников (B3).

        Подпись каталога и ключ канала сверяются в mesh.client; здесь -
        применение LWW-зеркала (версии строк сравниваются только внутри
        одного узла) и журнал по каждому адресату.
        """
        return super().catalog_refresh(request)

    def catalog_list(self, request=None) -> dict:
        """Зеркало для диалога: строки с автором и признаком «есть у меня»."""
        return super().catalog_list(request)

    def catalog_restore(self, request=None) -> dict:
        """Восстановить файл строки из каталога участника (mesh.fetch).

        Только по СВОЕЙ строке - продуктовое правило: чужие метаданные не
        принимаются, сверять нечего. Канал привязывается ключом автора
        каталога (mesh_peers = addr@origin): запрос уйдёт только по
        подтверждённой личности.
        """
        return super().catalog_restore(request)

    def catalog_restore_friend(self, request=None) -> dict:
        """Забрать файл у друга по ЧУЖОЙ строке (этап 2.1, §6(б)).

        Строка в индекс НЕ заводится (правило B3 остаётся): файл
        ложится с пофайловым провенансом origin=friend; хеш - из
        подписанного манифеста автора каталога, sha256 сверяется.
        """
        return super().catalog_restore_friend(request)

    def catalog_forget(self, request=None) -> dict:
        """Забыть зеркало участника (строки уходят, устройства не трогаются)."""
        return super().catalog_forget(request)

    # ------------------------------------------------------------------ #
    #  B1: разовая передача по коду (magic-wormhole в отдельном venv)
    # ------------------------------------------------------------------ #

    def wormhole_status(self, request=None) -> dict:
        """Установлен ли wormhole; busy - идёт установка/передача."""
        return super().wormhole_status(request)

    def wormhole_setup(self, request=None) -> dict:
        """Поставить wormhole в изолированный venv (фоном, один раз)."""
        return super().wormhole_setup(request)

    def wormhole_send(self, request=None) -> dict:
        """Отправить файл по коду: код и ход печатаются в журнал."""
        return super().wormhole_send(request)

    def wormhole_receive(self, request=None) -> dict:
        """Принять файл по коду в папку загрузок (или указанную)."""
        return super().wormhole_receive(request)

    # ------------------------------------------------------------------ #
    #  ffmpeg: докачка по согласию (GPL не вшиваем - см. ffmpeg_installer)
    # ------------------------------------------------------------------ #

    def ffmpeg_start(self, request=None) -> dict:
        """Скачать ffmpeg. Только по явному нажатию пользователя."""
        return super().ffmpeg_start(request)

    def ffmpeg_stop(self) -> dict:
        """Отменить идущую установку (частичные файлы убирает воркер)."""
        return super().ffmpeg_stop()

    # ------------------------------------------------------------------ #
    #  Аккаунты Google: копии кук, привязанные к источникам (google_auth)
    # ------------------------------------------------------------------ #

    def account_import(self, request=None) -> dict:
        """Импорт cookies.txt (Netscape) -> новый аккаунт.

        Окна диалога больше нет (переложение запуска 09.11.2026): куки
        приходят в запросе - содержимое файла (`text`) или путь на машине
        сервера (`path` - локальный вызов человека у сервера). Отсутствие
        содержимого названо причиной: молчания и выдуманного аккаунта нет.
        """
        return super().account_import(request)

    def account_forget(self, request=None) -> dict:
        """Забыть аккаунт: удалить копию кук и запись реестра."""
        return super().account_forget(request)

    # ------------------------------------------------------------------ #
    #  OAuth (installed app + PKCE) и метаданные Data API (этап G2)
    # ------------------------------------------------------------------ #

    def oauth_start(self, request=None) -> dict:
        """Начать OAuth-вход (installed app + PKCE + loopback 127.0.0.1).
        client_id - публичный из настройки «OAuth client_id» (или из request),
        client_secret нет нигде. Окно не ждёт: цикл идёт в своём потоке,
        отказ виден в oauth_status и в журнале."""
        return super().oauth_start(request)

    def oauth_status(self) -> dict:
        """Состояние OAuth для UI: фаза цикла + configured/signed_in из
        oauth.status (значения токенов и client_id не возвращаются)."""
        return super().oauth_status()

    def oauth_forget(self) -> dict:
        """Забыть OAuth-вход: удалить refresh-токен из профиля."""
        return super().oauth_forget()

    def data_api_status(self) -> dict:
        """Состояние Data API: флаги наличия ключа/входа, значения молчат."""
        return super().data_api_status()

    def data_api_meta(self, request=None) -> dict:
        """Метаданные одиночного видео: Data API (если включён и настроен),
        после отказа/не настройки - обычный скрейп. Ничего не пишет в базу:
        честный dict с источником метаданных и причиной отката."""
        return super().data_api_meta(request)

    # ------------------------------------------------------------------ #
    #  Расписание
    # ------------------------------------------------------------------ #

    # ------------------------------------------------------------------ #
    #  Очередь загрузки
    # ------------------------------------------------------------------ #

    def queue_start(self) -> dict:
        """Запустить качалку: берёт queued по порядку, ставит downloaded."""
        return super().queue_start()

    def queue_stop(self) -> dict:
        """Остановить: текущая закачка вернётся в очередь, файл останется."""
        return super().queue_stop()

    def queue_retry(self, request=None) -> dict:
        """Упавшие снова в очередь (и сразу запускаем, если стояли).

        request.attempt_chain=True - «попробовать другую дорогу» (M13):
        для этого прогона забываем выигравшую дорогу площадки, поэтому
        цепочка дорог выкачки проходит список заново, а не повторяет прежний
        способ (ничего не меняет в сети пользователя - обход DPI не трогается).
        """
        return super().queue_retry(request)

    # ------------------------------------------------------------------ #
    #  Синхронизация источников: переснять каждый источник и применить diff
    # ------------------------------------------------------------------ #

    def sync_start(self, request=None) -> dict:
        """Актуализация: снапшот источников -> diff -> запись, а по
        умолчанию сразу и второй этап - метаданные видео вне источников.

        request:
          source_id - синк одного источника (без второго этапа);
          meta_after - выполнять ли второй этап (по умолчанию True:
            любая «синхронизация всё» - полная актуализация; так же
            ведут себя таймер расписания и --sync под планировщик).
        """
        return super().sync_start(request)

    def sync_stop(self) -> dict:
        """Остановить между источниками, между чанками и на этапе 2
        (БД не пострадает): гасим и второй этап, если он уже идёт."""
        return super().sync_stop()

    def sync_queue_new(self, request=None) -> dict:
        """«Поставить новые в очередь» после синка в частичном/ручном режиме."""
        return super().sync_queue_new(request)


def headless_sync() -> int:
    """`python omnistash.py --sync`: синхронизация и очередь, без окна.

    Заточен под планировщик Windows: отработал, вышел, код возврата что-то
    говорит о результате. Журнал при этом пишется в omnistash.log, поэтому
    после запуска видно, что произошло.

      0 - синк отработал (в том числе «нечего качать»);
      1 - запуск не удался: нет источников или ошибка старта;
      2 - синк отработал, но у части источников были ошибки.
    """
    api = Api()
    try:
        started = api.sync_start()
        if started.get("error"):
            print(started["error"])
            return 1
        thread = api._sync_thread
        while thread is not None and thread.is_alive():
            time.sleep(0.5)

        results = list(api._sync.get("results") or [])
        errors = [row for row in results if row.get("error")]
        new_total = sum(int(row.get("new") or 0) for row in results)
        queued = int(api._sync.get("queued") or 0)

        downloaded = 0
        pending = repo.stats(api.db.conn)["queued"]
        if pending:
            # Режим «Полная» сам поставил строки в очередь - доедем их,
            # иначе задача планировщика ограничилась бы метаданными.
            api._log(f"--sync: качаю {pending} строк")
            api.dl.start()
            deadline = time.time() + 3600
            while api.dl.state.get("running") and time.time() < deadline:
                time.sleep(1.0)
            downloaded = int(api.dl.state.get("done") or 0)

        print(f"источников: {len(results)}, новых видео: {new_total}, "
              f"в очередь: {queued}, ошибок источников: {len(errors)}, "
              f"скачано: {downloaded}")
        for row in errors:
            print(f"  ! {row.get('title')}: {row.get('error')}")
        return 2 if errors else 0
    finally:
        api._close()


LISTENER_WAIT_SECONDS = 10.0


def _wait_for_listener(api, timeout: float = LISTENER_WAIT_SECONDS) -> bool:
    """Дождаться слушателя после Api(), но не ждать заведомый отказ.

    `_serve_apply` в Api.__init__ синхронный: к возврату Api уже известно
    либо «поднят», либо причина отказа. Ждать десять секунд после отказа или
    при выключенном доступе - это и был молчаливый простой dev-запуска.
    """
    if not api._current_settings().get("serve_enabled"):
        return api._serve_server.running
    deadline = time.time() + timeout
    while not api._serve_server.running and not api._serve_listen_error:
        if time.time() >= deadline:
            break
        time.sleep(0.05)
    return api._serve_server.running


def run(serve: bool = False, dev_window: bool = False,
        window: bool = False) -> int:
    """Запуск процесса сервера - headless (решение человека от 09.11.2026:
    окно программы - Flutter `omnistash_ui.exe`, старое pywebview-окно
    больше не поднимается; docs/FLUTTER-TRANSITION.md).

    Процесс владеет индексом, хранилищами, очередью и фоновыми воркерами;
    HTTPS-слушатель поднимается только при включённом `serve_enabled`
    (согласие человека, docs/SERVER-CLIENT.md §2). `serve` (--serve) - тот
    же запуск: сводка состояния доступа печатается в терминал (планировщик
    и человек видят «не поднят» с причиной, а не молчание).

    `dev_window` (--dev-window, debug.bat [1]) - согласие, которое человек
    печатает в консоли: слушатель поднимается на loopback (наружу ничего не
    уходит - `bind.resolve` для loopback согласия наружу не требует), ключ
    окна выдаётся тем же реестром, что обслуживает клиентов наружу
    (app/http/devlaunch.py), адрес/ключ/пин пишутся в dev_client.env профиля
    и `omnistash_ui.exe` запускается с ними. Значение токена в консоль не
    печатается; бинарь не построен - причина названа (debug.bat [I]).

    `window` (--window, ярлык установленной копии) - продуктовый путь: тот же
    loopback-слушатель, но ключ и адрес окно получает из
    `%LOCALAPPDATA%\\Omnistash\\window_client.json`
    (app/http/window_session.py), без переменных окружения. Сервер ждёт
    закрытия окна и завершается вместе с ним; при выходе ключ отзывается, а
    файл удаляется. Занятый порт назван причиной и предложением сменить
    `serve_port`.

    Код возврата != 0 - сервер не поднялся, слушатель не выдан или окно не
    запущено. Ctrl+C - остановка сервера (код 0).
    """
    if hasattr(sys.stdout, "reconfigure"):
        try:
            # line_buffering: в режиме логов строки журнала видны сразу, даже
            # когда stdout перенаправлен в файл (debug.bat [1]).
            sys.stdout.reconfigure(encoding="utf-8", errors="replace",
                                   line_buffering=True)
        except (OSError, ValueError):
            pass

    from .http import devlaunch, window_session

    if dev_window or window:
        # Настройки пишутся до старта Api: _serve_apply на boot читает
        # новые значения и слушатель поднимается вместе с процессом.
        settings.set_value("serve_enabled", True)
        settings.set_value("serve_bind", "loopback")

    api = None
    try:
        api = Api()
        if serve or dev_window or window:
            # Ждём не дольше 10 с и не ждём заведомый отказ: причина уже есть.
            _wait_for_listener(api)

        state = api.serve_state()
        if state["running"]:
            print(f"Доступ по HTTPS: {state['url']} "
                  f"(режим: {state['mode']}, слушает: {state['bind']}, "
                  f"согласие наружу: {'принято' if state['consent'] else 'не принято'}, "
                  f"ключей: {state['count']})")
            api._log(f"Доступ по HTTPS поднят: {state['url']} "
                     f"(режим {state['mode']}, ключей: {state['count']})")
        elif state.get("listen_error"):
            reason = str(state["listen_error"])
            hint = ""
            if "10013" in reason or "10048" in reason:
                hint = (" - порт занят другим процессом; смените serve_port "
                        "или остановите службу, которая его держит")
            print(f"Доступ по HTTPS не поднят (порт {state.get('port')}): "
                  f"{reason}{hint}", file=sys.stderr)
            api._log(f"Доступ по HTTPS не поднят (порт {state.get('port')}): "
                     f"{reason}{hint}")
        elif state["problem"]:
            print(f"Доступ по HTTPS: {state['problem']}", file=sys.stderr)
            api._log(f"Доступ по HTTPS: {state['problem']}")
        elif state["error"]:
            print(f"Доступ по HTTPS не поднят: {state['error']}",
                  file=sys.stderr)
            api._log(f"Доступ по HTTPS не поднят: {state['error']}")
        else:
            print("Доступ по HTTPS не поднят: включите «Доступ по HTTPS» "
                  "(serve_enabled); сервер работает без слушателя",
                  file=sys.stderr)
            api._log("Доступ по HTTPS не поднят: serve_enabled выключен - "
                     "флаг включения доступа это согласие человека")

        if dev_window:
            if not state["running"]:
                print("Flutter-окно не запущено: слушатель не поднят "
                      "(причина - строка выше)", file=sys.stderr)
                api._close()
                return 1
            tokens = api._serve_server.tokens_store
            pairing = api._serve_server.pairing
            if tokens is None or pairing is None:
                print("Flutter-окно не запущено: реестр ключей или коды "
                      "привязки не открыты (причина - строка выше)",
                      file=sys.stderr)
                api._close()
                return 1
            try:
                result = devlaunch.issue_key(tokens, pairing)
            except Exception as exc:  # noqa: BLE001 - причина важнее трейса
                print(f"Ключ окна не выдан: {exc}", file=sys.stderr)
                api._log(f"Dev-запуск: ключ не выдан: {exc}")
                api._close()
                return 1
            if not result.get("ok"):
                print(f"Ключ окна не выдан: {result['error']}", file=sys.stderr)
                api._log(f"Dev-запуск: ключ не выдан: {result['error']}")
                api._close()
                return 1
            pin = api._serve_server.cert_der_sha256
            if not pin:
                print("Ключ окна не выдан: сертификат слушателя не разобран "
                      "- пин неизвестен", file=sys.stderr)
                api._log("Dev-запуск: сертификат слушателя не разобран - пин пуст")
                api._close()
                return 1
            try:
                devlaunch.write_env(devlaunch.env_path(), state["url"],
                                    result["token"], pin)
            except OSError as exc:
                print(f"Dev-ключ не записан в dev_client.env: {exc}",
                      file=sys.stderr)
                api._log(f"Dev-запуск: dev_client.env не записан: {exc}")
                api._close()
                return 1
            print(f"Dev-ключ выдан окну (права: {'+'.join(result['scopes'])}, "
                  f"прежних dev-ключей снято: {result['dev_revoked_prev']})")
            print("Значение токена в консоль не печатается: dev_client.env "
                  "в папке профиля")
            api._log(f"Dev-запуск: ключ выдан ({result['label']}), слушатель "
                     "на loopback, окно - Flutter omnistash_ui.exe")
            window_env = devlaunch.read_env(devlaunch.env_path())
            missing = [key for key in devlaunch.ENV_KEYS
                       if not window_env.get(key)]
            if missing:
                # read_env не бросает на битом/чужом файле - окно получило
                # бы пустое окружение и упало бы «непонятно почему».
                print("Flutter-окно не запущено: dev_client.env не прочитан "
                      f"(нет ключей: {', '.join(missing)})", file=sys.stderr)
                api._log("Dev-запуск: dev_client.env не прочитан (нет ключей: "
                         + ", ".join(missing) + ")")
                api._close()
                return 1
            spawn = devlaunch.spawn_window(
                window_env, logs=os.environ.get("OMNISTASH_LOG_STDOUT") == "1")
            if not spawn["ok"]:
                print(spawn["error"], file=sys.stderr)
                api._log(f"Dev-запуск: {spawn['error']}")
                api._close()
                return 1
        elif window:
            def refuse(text: str) -> int:
                """Отказ окну: текст в консоль/журнал и нативное окно, если
                консоли нет (ярлык запускает exe без консоли)."""
                print(text, file=sys.stderr)
                api._log(text)
                window_session.show_refusal(text)
                api._close()
                return 1

            if not state["running"]:
                reason = (state.get("listen_error") or state.get("problem")
                          or state.get("error"))
                return refuse(window_session.listener_refusal(
                    state.get("port"), reason))
            tokens = api._serve_server.tokens_store
            pairing = api._serve_server.pairing
            if tokens is None or pairing is None:
                return refuse("Окно не запущено: реестр ключей или коды "
                              "привязки не открыты (причина - строка выше)")
            try:
                result = window_session.issue_key(tokens, pairing)
            except Exception as exc:  # noqa: BLE001 - причина важнее трейса
                return refuse(f"Ключ окна не выдан: {exc}")
            if not result.get("ok"):
                return refuse(f"Ключ окна не выдан: {result['error']}")
            pin = api._serve_server.cert_der_sha256
            if not pin:
                return refuse("Ключ окна не выдан: сертификат слушателя не "
                              "разобран - пин неизвестен")
            path = window_session.session_path()
            issued = result["token"]
            window_proc = None
            try:
                try:
                    window_session.write_session(path, state["url"], issued,
                                                 pin)
                except OSError as exc:
                    return refuse(f"Файл подключения не записан ({path}): "
                                  f"{exc}")
                print(f"Ключ окна выдан (права: {'+'.join(result['scopes'])}, "
                      "прежних ключей окна снято: "
                      f"{result['window_revoked_prev']})")
                print(f"Файл подключения: {path} (значение токена в консоль "
                      "не печатается)")
                api._log(f"Запуск окна: ключ выдан ({result['label']}), "
                         "слушатель на loopback, файл подключения в профиле")
                spawn = window_session.spawn_window(
                    logs=os.environ.get("OMNISTASH_LOG_STDOUT") == "1")
                if not spawn["ok"]:
                    return refuse(spawn["error"])
                window_proc = spawn["proc"]
                print(f"Окно запущено (pid {spawn['pid']}); сервер работает, "
                      "пока окно открыто")
                code = window_session.wait_window(window_proc)
                window_proc = None
                if code != 0:
                    text = (f"Окно Omnistash завершилось с кодом {code}. "
                            "Перезапустите ярлык.")
                    print(text, file=sys.stderr)
                    api._log(f"Запуск окна: {text}")
                    window_session.show_refusal(text)
                    return 1
                print("Окно закрыто - сервер завершается")
                api._log("Запуск окна: окно закрыто - сервер завершается")
                return 0
            finally:
                if window_proc is not None:
                    window_session.stop_window(window_proc)
                if not window_session.revoke_key(tokens, issued):
                    api._log("Запуск окна: сессионный ключ не отозван")
                if not window_session.clear_session(path):
                    api._log(f"Запуск окна: файл подключения не удалён: {path}")
                api._close()
        else:
            print("Сервер без окна: окно программы - Flutter "
                  "omnistash_ui.exe (debug.bat [I]); добавь --dev-window, "
                  "чтобы запустить окно вместе с сервером")

        # Сервер живёт до остановки человеком: воркеры (очередь, синк, mesh)
        # в фоновых потоках, процесс закрывается через api._close().
        while True:
            time.sleep(0.5)
    except KeyboardInterrupt:
        print("Сервер остановлен (Ctrl+C)")
        if api:
            api._close()
        return 0
    except Exception as exc:  # noqa: BLE001 - сервер не поднялся, но причина видна
        print(f"Сервер не поднялся: {exc}", file=sys.stderr)
        traceback.print_exc()
        if api:
            api._close()
        return 1
