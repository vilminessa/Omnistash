"""Домен mesh: участие в mesh: сервер, DHT, mDNS, health-check и проброс.

Методы перенесены из класса Api (app/gui.py) без изменения тел:
Api наследует MeshMixin, поэтому имена и сигнатуры те же.
"""

from __future__ import annotations

import threading
import time

from .. import repo
from .. import sources
from ..mesh import client as mesh_client
from ..mesh import dht as mesh_dht
from ..mesh import fetch as mesh_fetch
from ..mesh import firewall as mesh_firewall
from ..mesh import mdns as mesh_mdns
from ..mesh import nat as mesh_nat
from ..mesh import pacing as mesh_pacing
from ..mesh import relay as mesh_relay
from ..mesh import server as mesh_server
from ..paths import profile_dir


class MeshMixin:
    """Участие в mesh: сервер, DHT, mDNS, health-check и проброс."""

    def _mesh_apply(self) -> None:
        """Применить настройки mesh под общим замком.

        Цикл stop->build->start (сервер, DHT, UPnP, mDNS) целиком под одним
        замком, как у слушателя доступа: два одновременных вызова (окно и
        HTTP с server_config) не могут поднять два PeerServer/DHT на одном
        порту или снять только что поднятый.
        """
        with self._mesh_lock:
            closing = getattr(self, "_closing", None)
            if closing is not None and closing.is_set():
                # Закрытие уже идёт: поднимать сервер заново нельзя -
                # он пережил бы закрытие базы.
                return
            try:
                self._mesh_apply_locked()
            except Exception as exc:  # noqa: BLE001 - окно не падает из-за mesh
                self._log(f"Mesh: сбой применения настроек: {exc}")

    def _mesh_apply_locked(self) -> None:
        """Поднять/остановить mesh-сервер, DHT-узел И UPnP-проброс.

        Сервер отдаёт только проверенные файлы (с известным sha256) и
        поднимается исключительно при включённом участии (согласие).
        DHT (UDP, тот же порт - другой транспорт) объявляет наши файлы
        и ищет участников без своих серверов. Проброс порта за NAT -
        отдельное согласие (mesh_upnp): роутер или не найден, или отказал
        - остаёмся на LAN, причина пишется в журнал (никаких падений).
        """
        # Снимок: settings_save параллельно очищает и заново заполняет
        # общий кэш - без снимка лимит мог прочитаться уже пустым (0 =
        # без лимита на перенос).
        config = dict(self._current_settings())
        want = bool(config.get("mesh_enabled"))
        port = int(config.get("mesh_port") or 38574)
        limits = (mesh_pacing.mb_to_bytes(config.get("mesh_max_mb")),
                  mesh_pacing.mbit_to_bps(config.get("mesh_rate_mbit")))
        if port != self._mesh_port:
            if self._mesh_server.running:
                self._mesh_server.stop()
            if self._mesh_dht.running:
                self._mesh_dht.stop_sync()
            self._nat_stop()    # проброс старого порта нам больше не нужен
            self._mesh_server = mesh_server.PeerServer(
                self.db, port, log=self._log,
                max_bytes=limits[0], rate_bps=limits[1],
                settings=self._current_settings)
            self._server_limits = limits
            self._mesh_dht = mesh_dht.DHTNode(
                log=self._log, port=port,
                persist=str(profile_dir() / mesh_dht.PEER_FILE))
            mesh_dht.set_current(None)
            self._mesh_port = port
        elif self._server_limits != limits:
            # Изменились лимиты переноса - сервер пересоздаём (они живут
            # в обработчике соединений), DHT не трогаем.
            if self._mesh_server.running:
                self._mesh_server.stop()
                self._log("Mesh-сервер: перезапуск - изменился лимит "
                          "переноса")
            self._mesh_server = mesh_server.PeerServer(
                self.db, self._mesh_port, log=self._log,
                max_bytes=limits[0], rate_bps=limits[1],
                settings=self._current_settings)
            self._server_limits = limits
        if want and bool(config.get("mesh_upnp", True)):
            if self._nat is None or self._nat.port != port:
                self._nat_stop()
                mapper = mesh_nat.PortMapper(port, log=self._log)
                self._nat = mapper
                mapper.start()   # фон: SSDP+SOAP к роутеру не блокируют
                self._log(f"UPnP: проброс порта {port} запрошен у роутера "
                          "(TCP+UDP); итог - следующей строкой журнала")
        else:
            self._nat_stop()
        if want:
            # Входящее правило брандмауэра (согласие дано при включении
            # mesh): без него сосед не откроет канал - фоном, один раз
            # за порт, отказ = готовая команда в журнале.
            if self._fw_port_done != port:
                self._fw_port_done = port
                threading.Thread(target=self._firewall_ensure,
                                 args=(port,), daemon=True,
                                 name="omnistash-firewall").start()
            # F2: порт в зоне типового DPI-перехвата + обнаружен
            # перехватчик - честное предупреждение (НЕ выключать его, а
            # сменить порт/добавить исключение).
            if mesh_firewall.in_dpi_zone(port) and not self._dpi_hinted:
                self._dpi_hinted = True
                threading.Thread(target=self._dpi_warn, args=(port,),
                                 daemon=True,
                                 name="omnistash-dpi-hint").start()
            if not self._mesh_server.running:
                try:
                    opened = self._mesh_server.start()
                except Exception as exc:  # noqa: BLE001 - старта нет = LAN не тронут
                    self._log(f"Mesh-сервер не поднялся (порт {port}): {exc}")
                else:
                    if self._mesh_server.running:
                        self._log(f"Mesh-сервер поднят: порт {opened} "
                                  "(TLS, отдаёт только проверенные файлы)")
                    else:
                        # start() вернулся, а потока уже нет: молчать нельзя -
                        # иначе «поднят» было бы ложью.
                        self._log(f"Mesh-сервер не поднялся (порт {port}): "
                                  "поток сервера не запустился")
            self._dht_apply()
            self._mdns_apply(config)
            self._health_apply(config)
        else:
            if self._mesh_server.running:
                self._mesh_server.stop()
                self._log("Mesh-сервер остановлен")
            if self._mesh_dht.running:
                self._mesh_dht.stop_sync()
                mesh_dht.set_current(None)
                self._log("DHT-узел остановлен")
            self._mdns_stop_all()
            if self._health is not None:
                self._health.stop()

    def _dht_apply(self) -> None:
        """Поднять DHT-узел и объявления - только если он действительно живой.

        `start_sync` ждёт открытия UDP-сокета не дольше 15 с, но по истечении
        срока возвращает номер порта как ни в чём не бывало: вызов считал
        «поднят» даже без transport. Здесь успех проверяется по `running`, и
        объявления не стартуют на мёртвом узле.
        """
        if self._mesh_dht.running:
            return
        try:
            udp = self._mesh_dht.start_sync()
        except Exception as exc:  # noqa: BLE001 - узел не поднялся
            self._log(f"DHT-узел не поднялся: {exc}")
            return
        if not self._mesh_dht.running:
            self._log("DHT-узел не поднялся: UDP-сокет не открылся за 15 с "
                      f"(порт {udp})")
            return
        mesh_dht.set_current(self._mesh_dht)
        self._log(f"DHT-узел поднят: udp {udp} "
                  "(вход через публичные роутеры + LAN)")
        self._start_announce()
        self._start_nick_announce()

    def _nat_stop(self) -> None:
        """Снять UPnP-проброс (снятие делает фон маппера, тут - только воля)."""
        mapper, self._nat = self._nat, None
        if mapper is not None:
            mapper.stop()

    def _firewall_ensure(self, port: int) -> None:
        """Правило входящего (фоном; сбой - строка в журнале, не авария)."""
        try:
            mesh_firewall.ensure_rules(port, self._log)
        except Exception:  # noqa: BLE001 - брандмауэр не должен валить
            self._log("Брандмауэр: проверка правил не удалась (см. "
                      "инструкцию в журнале выше, если она была)")

    def _dpi_warn(self, port: int) -> None:
        """Порт в зоне перехвата DPI-утилит? Сказать честно, не мешая.

        Пользователи в России живут с zapret-подобными программами -
        мы НЕ просим их выключать: сообщаем, что порт вне зоны
        перехвата (1000) или исключение в их программе решает вопрос.
        """
        try:
            if mesh_firewall.dpi_running():
                self._log(
                    f"Совместимость: обнаружен DPI-перехватчик "
                    f"(zapret/winws), а ваш порт {port} - в зоне их "
                    "перехвата (1024-65535/80/443). Выключать программу "
                    f"НЕ нужно: либо смените порт на 1000 (вне зоны, "
                    "настройка «Порт mesh-сервера»), либо добавьте наш "
                    "порт в исключения её конфига.")
        except Exception:  # noqa: BLE001 - подсказка не должна валить
            pass

    def mesh_request_video(self, request=None) -> dict:
        """Запросить файл у участников сети (явное действие человека).

        Сценарий: площадка заблокирована/упала, а файл есть у людей -
        DHT-объявления и зеркала каталогов дают адреса держателей.
        Запускается только по кнопке; результат - в журнале.
        """
        request = request or {}
        url = str(request.get("url") or "").strip()
        if not url:
            return {"error": "Нужна ссылка на видео"}
        try:
            info = sources.classify(url)
        except Exception as exc:  # noqa: BLE001 - кривая ссылка не должна валить
            return {"error": f"Ссылка не разобрана: {exc}"}
        remote_id = str(info.get("video_id") or "")
        platform = str(info.get("platform") or "")
        if not remote_id or not platform:
            return {"error": "Из ссылки не видно ID видео - сеть не знает, "
                             "что искать"}
        config = dict(self._current_settings())
        if not config.get("mesh_enabled"):
            return {"error": "Участие в mesh выключено: включите его в "
                             "настройках (секция Mesh), чтобы запрашивать "
                             "файлы у участников"}
        with self._lock:
            if self._mesh.get("running"):
                return {"error": "Запрос к участникам уже идёт"}
            self._mesh_stop.clear()
            self._mesh = {"running": True, "video_id": None,
                          "title": f"сеть: {remote_id}", "error": None,
                          "summary": None}
            self._claim_heavy("mesh")
        dest = str(config.get("dest_dir") or profile_dir())

        def work() -> None:
            try:
                result = mesh_fetch.fetch_from_network(
                    self.db.conn, remote_id, platform=platform,
                    dest_dir=dest, log=self._log, stop=self._mesh_stop,
                    max_bytes=mesh_pacing.mb_to_bytes(
                        config.get("mesh_max_mb")),
                    rate_bps=mesh_pacing.mbit_to_bps(
                        config.get("mesh_rate_mbit")))
            except Exception as exc:  # noqa: BLE001 - воркер не валит
                self._log(f"Mesh: запрос в сеть упал: {exc}")
                result = {"ok": False, "reason": str(exc)}
            with self._lock:
                self._mesh.update(
                    running=False,
                    summary=("Получено из сети участников"
                             if result.get("ok")
                             else f"Сеть не смогла: {result.get('reason')}"),
                    error=None if result.get("ok")
                    else result.get("reason"))
                self._release_heavy("mesh")

        thread = threading.Thread(target=work, name="omnistash-net-fetch",
                                  daemon=True)
        with self._lock:
            self._mesh_thread = thread
        thread.start()
        self._log(f"Mesh: запрос файла {remote_id} ({platform}) у сети "
                  "участников (площадка недоступна)")
        return {"ok": True, "remote_id": remote_id}

    def relay_cancel(self, request=None) -> dict:
        """«Отклонить» relay-запрос: снять строку с очереди, записать declined.

        Снимается только relay-строка: она опознаётся по журналу (была
        выдача accepted) и по статусу queued - качающееся или скачанное
        не трогается. Отказ называет причину, в журнал дописывается
        declined с ней же.
        """
        request = request or {}
        remote_id = str(request.get("remote_id") or "").strip()
        if not remote_id:
            return {"ok": False, "reason": "не назван remote_id"}
        result = mesh_relay.cancel(
            self.db.conn, remote_id=remote_id,
            reason=str(request.get("reason") or "отклонено получателем"))
        if result.get("ok"):
            self._log(f"Relay: запрос {remote_id} отклонён - снят с очереди")
        return result

    def relay_journal(self, request=None) -> dict:
        """Журнал relay: последние решения - выдачи, отказы, квоты.

        requester - фильтр по ключу запросчика, limit - сколько строк
        (1..1000, по умолчанию 100). Новые сверху.
        """
        request = request or {}
        try:
            limit = max(1, min(1000, int(request.get("limit") or 100)))
        except (TypeError, ValueError):
            limit = 100
        requester = str(request.get("requester") or "").strip() or None
        return {"rows": mesh_relay.journal(self.db.conn, requester=requester,
                                          limit=limit)}

    def _mdns_apply(self, config: dict) -> None:
        """Поднять/перенастроить mDNS при включённом участии.

        Смена порта = новая пара объявл/поиск; смена ника - мягкая
        перерегистрация сервиса. Без zeroconf оба старта честно
        откажутся строкой в журнале (см. app.mesh.mdns).
        """
        if not config.get("mesh_mdns", True):
            self._mdns_stop_all()
            return
        port = int(config.get("mesh_port") or 38574)
        nick = mesh_dht.clean_nick(config.get("mesh_nick"))
        announcer = self._mdns_announcer
        browser = self._mdns_browser
        # Ранний выход только когда живы ОБА: объявление без поиска -
        # половина mDNS, и раньше она оставалась такой до перезапуска.
        if (announcer is not None and announcer.port == port
                and browser is not None and browser.running):
            announcer.set_nick(nick)
            return
        self._mdns_stop_all()
        self._mdns_announcer = mesh_mdns.Announcer(port, nick, log=self._log)
        self._mdns_announcer.start()
        self._mdns_browser = mesh_mdns.Browser(self._mdns_on_found,
                                               log=self._log)
        self._mdns_browser.start()

    def _mdns_stop_all(self) -> None:
        browser, announcer = self._mdns_browser, self._mdns_announcer
        self._mdns_browser = self._mdns_announcer = None
        if browser is not None:
            browser.stop()
        if announcer is not None:
            announcer.stop()

    def _mdns_on_found(self, addr: str, port: int, nick: str) -> None:
        """Колбэк mDNS (свой поток): запомнить найти и оповестить о новых."""
        if port == self._mesh_port and addr == mesh_mdns.lan_ip():
            return                            # это собственное объявление
        with self._lock:
            known = self._mdns_found.get(addr)
            self._mdns_found[addr] = {"port": int(port), "nick": nick,
                                      "ts": time.time()}
        if not known:
            self._log(f"mDNS: найден участник {addr}:{port}"
                      + (f" (ник {nick})" if nick else ""))

    def _health_apply(self, config: dict) -> None:
        """Поднять health-check при включённом участии (идемпотентно)."""
        if self._health is None:
            from ..mesh import health as mesh_health
            self._health = mesh_health.HealthChecker(
                probe_fn=self._health_probe,
                devices_fn=self._health_devices,
                on_change=self._health_record,
                log=self._log)
        if not self._health.running:
            try:
                self._health.start()
            except Exception as exc:  # noqa: BLE001 - старт не должен валить Api
                self._log(f"health-check не поднялся: {exc}")
                return
            if not self._health.running:
                self._log("health-check не поднялся: поток не запустился")

    @staticmethod
    def _health_probe(addr: str, expect: str | None = None):
        """Тихая проба: handshake + аттестация, без id и запросов."""
        return mesh_client.probe(addr, expect=expect, pin=False,
                                 timeout=4.0)

    def _health_devices(self) -> list:
        """Кого проверяем: устройства с адресом, без отозванных."""
        out = []
        for device in repo.truststore_list(self.db.conn):
            if device.get("revoked_at") or not device.get("last_addr"):
                continue
            out.append((device["pubkey"], device["last_addr"]))
        return out

    def _health_record(self, pubkey: str, status: str,
                       detail: str = "") -> str | None:
        """Записать статус; при «ожил» обновить свежесть адреса."""
        previous = repo.peer_health_set(self.db.conn, pubkey, status,
                                        detail)
        if status == "alive":
            device = repo.truststore_get(self.db.conn, pubkey)
            addr = str((device or {}).get("last_addr") or "")
            if addr:
                repo.peer_addr_add(self.db.conn, pubkey, addr, "health")
        return previous.get("was")

    def _dht_prepare_announce(self) -> None:
        """Перед анонсом: внешний IP для BEP42 И решение о публикации.

        UPnP уже знает внешний адрес - подсказываем сразу; остальное
        узел выучит из поля ip в ответах соседей (для BEP42-ид). Но
        ПУБЛИКОВАТЬ адрес посторонним можно только при живом пробросе:
        без него публичный адрес мёртв, а у машин за одним NAT он
        одинаков (замер живой пары: обе машины - один внешний адрес и порт) -
        чужой поиск пошёл бы на чужой порт.
        """
        mapper = self._nat
        if mapper is not None:
            if mapper.external_ip:
                self._mesh_dht.learn_external_ip(mapper.external_ip)
            state = mapper.state()
            self._mesh_dht.set_publish_public(
                bool(state.get("enabled") and state.get("external_ip")))
        else:
            self._mesh_dht.set_publish_public(False)
        self._mesh_dht.ensure_ready(timeout=15.0)

    def _start_nick_announce(self) -> None:
        """Объявить ник в каталоге имён DHT (фоном, только при участии).

        Смена ника во время объявления НЕ теряется: живой поток молча
        отбрасывал новое значение (в профиле один ник, в DHT другой -
        проверено на живой сессии). Теперь воркер после каждого
        объявления перечитывает настройку и повторяет, пока ник не
        стабилизируется.
        """
        if self._mesh_dht is None or not self._mesh_dht.running:
            return
        self._nick_dirty = True
        if self._nick_thread is not None and self._nick_thread.is_alive():
            return              # работающий воркер сам перечитает (dirty)

        def worker() -> None:
            announced = None
            for _ in range(6):
                self._nick_dirty = False
                config = dict(self._current_settings())
                nick = mesh_dht.clean_nick(config.get("mesh_nick"))
                if not mesh_dht.nick_ok(nick):
                    self._log(f"DHT: ник «{nick}» не объявляется: не "
                              "проходит правила (2-32 символа; буквы, цифры, "
                              "пробел, дефис, подчёркивание)")
                    return
                if nick != announced:
                    if not self._mesh_dht.running:
                        return
                    self._dht_prepare_announce()
                    if not self._mesh_dht.running:
                        return
                    accepted = self._mesh_dht.announce_name_sync(
                        nick, self._mesh_port)
                    announced = nick
                    self._nick_last = {"nick": nick,
                                       "accepted": int(accepted or 0)}
                    if accepted:
                        self._log(f"DHT: ник «{nick}» объявлен (порт "
                                  f"{self._mesh_port}, приняли {accepted})")
                    elif not self._mesh_dht.publish_public:
                        self._log(f"DHT: ник «{nick}» объявлен только "
                                  "локально (UPnP не поднялся - публичный "
                                  "адрес не разбрасываем, LAN-соседи видят "
                                  "напрямую)")
                    else:
                        self._log(f"DHT: ник «{nick}» пока не объявился - "
                                  "повторит maintenance, когда сеть будет "
                                  "доступна")
                if not self._nick_dirty:
                    return          # ник стабилен - всё объявлено
            self._log("DHT: ник меняется слишком часто - сохраните его "
                      "ещё раз, когда поиск успокоится")

        self._nick_thread = threading.Thread(
            target=worker, daemon=True, name="omnistash-mesh-nick")
        self._nick_thread.start()

    def _start_announce(self) -> None:
        """Объявить имеющиеся файлы в DHT - фоном, один раз за включение."""
        if (self._announce_thread is not None
                and self._announce_thread.is_alive()):
            return

        def worker() -> None:
            # Страховка: ручные адреса (mesh_peers) - в таблицу контактов.
            # Если multicast/DHT не помогает (заблокированный hello и
            # т.п.), прямые запросы к известным адресам всё равно работают.
            config = dict(self._current_settings())
            entries = [part.split("@", 1)[0].strip()
                       for part in
                       str(config.get("mesh_peers") or "")
                       .replace(";", ",").split(",") if part.strip()]
            if entries:
                try:
                    added = self._mesh_dht.add_contacts_sync(entries)
                    self._log(f"DHT: ручные адреса в таблице: "
                              f"{added} из {len(entries)}")
                except Exception as exc:  # noqa: BLE001 - страховка не валит
                    self._log(f"DHT: ручные адреса не добавлены: {exc}")
            conn = self.db.conn
            rows = conn.execute(
                """SELECT DISTINCT v.remote_id
                     FROM videos v JOIN files f ON f.video_id = v.id
                    WHERE f.kind='video' AND f.missing=0
                      AND f.hash IS NOT NULL AND v.platform <> 'local'
                    ORDER BY v.remote_id""").fetchall()
            self._dht_prepare_announce()
            attempted = ok = failed = 0
            last_error = None
            for row in rows:
                if not self._mesh_dht.running:
                    break
                attempted += 1
                try:
                    self._mesh_dht.announce_sync(row["remote_id"],
                                                 self._mesh_port)
                except Exception as exc:  # noqa: BLE001 - одно не валит все
                    failed += 1
                    last_error = exc
                else:
                    ok += 1
                if attempted % 50 == 0:
                    self._log(f"DHT: объявлено {ok}/{len(rows)}")
            if failed:
                self._log(f"DHT: не объявлено {failed} из {attempted}: "
                          f"{last_error}")
            if attempted < len(rows):
                self._log(f"DHT: объявление прервано на {attempted}/"
                          f"{len(rows)} - узел остановлен")
            if ok:
                self._log(f"DHT: объявлено файлов {ok} из {len(rows)} "
                          f"(порт {self._mesh_port})")

        self._announce_thread = threading.Thread(
            target=worker, daemon=True, name="omnistash-mesh-announce")
        self._announce_thread.start()

    def _mesh_worker(self, row: dict, config: dict, dest_dir: str) -> None:
        try:
            ok = mesh_fetch.restore(self.db.conn, row, config, dest_dir,
                                    log=self._log, stop=self._mesh_stop,
                                    reason="запрос из карточки")
        except Exception as exc:  # noqa: BLE001 - воркер не должен молча умереть
            self._log(f"Mesh: запрос упал: {exc}")
            with self._lock:
                self._mesh.update(running=False, error=str(exc),
                                  summary=f"Ошибка: {exc}")
                self._release_heavy("mesh")
            return
        if self._mesh_stop.is_set():
            summary = "Остановлено"
        elif ok:
            summary = "Файл получен от участников"
        else:
            summary = "Не удалось получить у участников (см. журнал)"
        with self._lock:
            self._mesh.update(running=False, summary=summary,
                              error=None if ok else summary)
            self._release_heavy("mesh")
            if ok:
                self._heavy_at = 0.0
