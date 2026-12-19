"""Домен peers: соседи, доверие и сверка SAS (B0/B1/1.1).

Методы перенесены из класса Api (app/gui.py) без изменения тел:
Api наследует PeersMixin, поэтому имена и сигнатуры те же.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import os
import threading
import time

from .. import repo
from .. import settings
from .. import storages as storages_mod
from ..mesh import channel as mesh_channel
from ..mesh import client as mesh_client
from ..mesh import dht as mesh_dht
from ..mesh import feedback as mesh_feedback
from ..mesh import identity as mesh_identity
from ..mesh import mdns as mesh_mdns


class PeersMixin:
    """Соседи, доверие и сверка SAS (B0/B1/1.1)."""

    def peer_profile(self, request=None) -> dict:
        """Мой профиль для диалога «Участники» (+ статус для диагностики).

        Ключ идентичности создаётся здесь при первом открытии (а не при
        каждом старте окна): участнику, который никогда не включал mesh,
        файл ключа не нужен.
        """
        _key, pub = mesh_identity.get_identity()
        self._truststore_seed()      # пины могли прийти с прошлого раза
        config = self._current_settings()
        nick = mesh_dht.clean_nick(config.get("mesh_nick"))
        node = self._mesh_dht
        repo_peer_health = repo.peer_health(self.db.conn)   # 1.4
        status = {
            "dht": bool(node is not None and node.running),
            "nodes": len(node.table) if node is not None else 0,
            "external_ip": (node.external_ip
                            if node is not None else None) or "",
            "hello_rx": int(getattr(node, "hello_rx", 0)
                            if node is not None else 0),
            "nick_last": dict(self._nick_last or {}),
            "upnp": (self._nat.state().get("reason", "")
                     if self._nat is not None else "выключен (настройка)"),
            "mdns": {"available": mesh_mdns.available(),
                     "running": bool(self._mdns_browser is not None
                                     and self._mdns_browser.running),
                     "found": len(self._mdns_found)},
        }
        return {"pubkey": pub.hex(),
                "fingerprint": mesh_identity.fingerprint(pub),
                "nick": nick,
                "nick_valid": mesh_dht.nick_ok(nick),
                "enabled": bool(config.get("mesh_enabled")),
                "strict": bool(config.get("mesh_strict")),
                "dht": status["dht"],
                "devices": [
                    {**device,
                     "path": mesh_dht.path_class(device.get("last_addr")
                                                 or ""),
                     "health": (repo_peer_health.get(device["pubkey"])
                                or {}).get("status"),
                     "health_at": (repo_peer_health.get(device["pubkey"])
                                   or {}).get("checked_at")}
                    for device in repo.truststore_list(self.db.conn)],
                "catalogs": repo.catalog_origins(self.db.conn),
                "status": status}

    def nick_search(self, request=None) -> dict:
        """Поиск участников по нику: каталог имён в DHT (B1).

        Точное совпадение без регистра - DHT не умеет частичных
        запросов (UI об этом пишет). Сеть отдаёт АДРЕСА; личность
        каждого адресата устанавливается здесь же - быстрым открытием
        TLS-канала (аттестация ключа, без пинов и без запросов видео):
        в результатах приходят отпечаток и метка «ключ запомнен».
        Коллизии (одни ник у разных ключей) - честно списком.
        """
        request = request or {}
        query = mesh_dht.clean_nick(request.get("query"))
        if not mesh_dht.nick_ok(query):
            return {"error": f"Введите ник от {mesh_dht.NICK_MIN} до "
                             f"{mesh_dht.NICK_MAX} символов: буквы, цифры, "
                             "пробел, дефис, подчёркивание"}
        if not self._current_settings().get("mesh_enabled"):
            return {"error": "Участие в mesh выключено в настройках "
                             "(секция Mesh)"}
        node = self._mesh_dht
        if node is None or not node.running:
            return {"error": "DHT-узел не поднят: включите участие и "
                             "дождитесь старта (журнал)"}
        if not len(node.table):
            return {"error": "DHT ещё набирает узлов (первые секунды "
                             "после старта) - повторите поиск"}
        found = node.name_lookup_sync(query)
        # F1b: пробы ПАРАЛЛЕЛЬНО и с коротким таймаутом - адресов теперь
        # несколько (LAN + VPN + публичный), мёртвые не должны копить
        # секунды последовательного ожидания (8x6с = 48с было).
        def check(item):
            addr = str(item.get("addr") or "")
            if not addr:
                return None
            try:
                # pin=False: поиск НЕ пишет пины - их оставляет явная
                # кнопка «Проверить адрес» (файл знакомств не растёт от
                # одного лишь любопытства).
                ident = mesh_client.probe(addr, expect=None, pin=False,
                                          timeout=2.5)
            except Exception:  # noqa: BLE001 - не отвечает/не наш канал
                return None
            if not ident:
                return None
            return {
                "nick": query,
                "addr": addr,
                "pubkey": ident,
                "fingerprint": mesh_identity.fingerprint(ident),
                "pinned": mesh_channel.pin_get(addr) == ident,
            }

        results = []
        batch = found[:8]
        if batch:
            with ThreadPoolExecutor(max_workers=min(8, len(batch))) as pool:
                for res in pool.map(check, batch):
                    if res:
                        results.append(res)
        self._log(f"Mesh: поиск «{query}» по каталогу имён - "
                  f"адресов {len(found)}, с ключом {len(results)}")
        # found - сколько вернула сеть (включая мусор публичного DHT):
        # без этого числа «ничего не найдено» не отличить от «адреса
        # есть, но канал/TLS их отсеял» - две РАЗНЫЕ болезни.
        return {"ok": True, "query": query, "results": results,
                "found": len(found)}

    def nick_probe(self, request=None) -> dict:
        """Проверить адрес кандидата: TLS-канал + аттестация ключа (B1).

        Ничего не качаем и id не отправляем: проверка в connect идёт до
        первого байта. Если ключа адресата раньше не было - первый
        контакт запомнит его (TOFU, mesh_pins.json). Полная сверка «12
        словами» - этап B2.
        """
        request = request or {}
        addr = str(request.get("addr") or "").strip()
        pubkey = str(request.get("pubkey") or "").strip().lower()
        if not addr or ":" not in addr:
            return {"error": "Адрес не указан (ожидается ip:порт)"}
        if not self._current_settings().get("mesh_enabled"):
            return {"error": "Участие в mesh выключено в настройках "
                             "(секция Mesh)"}
        had_pin = bool(mesh_channel.pin_get(addr))
        try:
            identity_hex = mesh_client.probe(addr, expect=pubkey or None)
        except mesh_channel.ChannelError as exc:
            return {"error": str(exc)}
        except TimeoutError:
            # F3: молчание ≠ отказ - это отдельная диагноз-ветка.
            return {"error": f"{addr} молчит: приложение на той стороне "
                             "не запущено ИЛИ трафик фильтруется "
                             "(DPI/zapret/брандмауэр). Выключать их не "
                             "нужно: попробуйте VPN-адрес пира "
                             "(Tailscale) или добавьте исключение для "
                             "нашего порта в DPI-программе."}
        except Exception as exc:  # noqa: BLE001 - адрес мог умереть
            return {"error": f"{addr} не отвечает: {exc}"}
        pinned = mesh_channel.pin_get(addr) == identity_hex
        # Ключ, открывший канал, - устройство в хранилище доверия: свежий
        # адрес запоминается всегда, а решения человека (сверка/отзыв)
        # переписываются только им.
        device = repo.truststore_add(self.db.conn, identity_hex, addr=addr)
        try:
            repo.peer_addr_add(self.db.conn, identity_hex, addr, "probe")
        except ValueError:
            pass                            # кривой ключ не должен валить
        self._log(f"Mesh: {addr} - канал открыт, ключ "
                  f"{identity_hex[:16]}… "
                  + ("(первый контакт - запомнен)" if not had_pin
                     else "(ключ запомнен)")
                  + f" [доверие: {device['status']}]")
        return {"ok": True, "identity": identity_hex,
                "fingerprint": mesh_identity.fingerprint(identity_hex),
                "pinned": pinned, "new_pin": pinned and not had_pin,
                "trust": device["status"], "label": device["label"],
                "revoked": bool(device["revoked_at"])}

    def _strict_autoload(self, device: dict) -> None:
        """Strict включается при ПЕРВОМ подтверждённом устройстве (1.2).

        Повторные подтверждения НЕ включают режим, выключенный человеком:
        авто-включение работает, только пока в truststore не было
        подтверждённых устройств до этой операции.
        """
        try:
            others = repo.truststore_verified(self.db.conn) - {
                str(device.get("pubkey") or "")}
            if others or self._current_settings().get("mesh_strict"):
                return
            settings.set_value("mesh_strict", True)
            with self._lock:
                self._settings_rev += 1
                self._settings_cache.clear()
            settings.reload_if_changed(self._settings_cache)
            self._log("Mesh: strict включён автоматически - первое "
                      "подтверждённое устройство (выключается явно в "
                      "настройках, секция Mesh)")
        except Exception as exc:  # noqa: BLE001 - авто-включение не критично
            self._log(f"Mesh: strict не удалось включить: {exc}")

    def _truststore_seed(self) -> None:
        """Перенос TOFU-пинов адресов в устройства (идемпотентно, один раз).

        mesh_pins.json остаётся транспортным кэшем «адрес -> ключ», но
        человеку нужен список устройств - заводим его из уже запомненного.
        Сбой посева не должен мешать старту окна.
        """
        try:
            imported = repo.truststore_import_pins(self.db.conn,
                                                   mesh_channel.pins())
            if imported:
                self._log(f"Mesh: перенесено пинов в хранилище доверия "
                          f"(устройства): {imported}")
        except Exception as exc:  # noqa: BLE001 - старт окна важнее посева
            self._log(f"Mesh: перенос пинов в устройства не удался: {exc}")

    def trust_op(self, request=None) -> dict:
        """Операции над устройством: verify / revoke / restore / label / forget.

        «Подтвердить» - решение ЧЕЛОВЕКА после сверки отпечатка (при
        личном общении или по видеосвязи): программа личность не
        доказывает, она фиксирует решение и держит барьер в mesh.fetch
        (отзыв отсекает манифесты и файлы устройства, включая будущие).
        """
        request = request or {}
        op = str(request.get("op") or "")
        pubkey = str(request.get("pubkey") or "")
        labels = {"verify": "подтверждено", "revoke": "доверие отозвано",
                  "restore": "отзыв снят (TOFU)", "label": "имя изменено"}
        try:
            if op == "verify":
                device = repo.truststore_verify(self.db.conn, pubkey)
            elif op == "revoke":
                device = repo.truststore_revoke(self.db.conn, pubkey)
            elif op == "restore":
                device = repo.truststore_restore(self.db.conn, pubkey)
            elif op == "label":
                device = repo.truststore_set_label(
                    self.db.conn, pubkey, str(request.get("label") or ""))
            elif op == "forget":
                forgotten = repo.truststore_forget(self.db.conn, pubkey)
                # Пины адресов этого ключа снимаем тоже: иначе файл
                # знакомств высевал бы устройство заново при каждом
                # открытии диалога.
                pins_dropped = (mesh_channel.pin_del_key(pubkey)
                                if forgotten else 0)
                if forgotten:
                    self._log(f"Mesh: устройство {pubkey[:16]}… забыто "
                              f"(снято пинов: {pins_dropped}); при новом "
                              "контакте вернётся как TOFU")
                return {"ok": True, "forgotten": forgotten,
                        "pins_dropped": pins_dropped}
            else:
                return {"error": f"Неизвестная операция: {op!r}"}
        except ValueError as exc:
            return {"error": str(exc)}
        if op == "verify":
            self._strict_autoload(device)
        self._log(f"Mesh: устройство {pubkey[:16]}… - {labels.get(op, op)}")
        return {"ok": True, "device": device}

    def trust_sas_begin(self, request=None) -> dict:
        """Начать SAS-сверку: вернуть показ выбранного формата.

        method выбирает инициатор (words/emoji/icons/digits); показ
        бывает строкой (digits), списком (words/emoji) или списком SVG
        (icons) - UI рисует что пришло. Пин не пишется: устройство
        подтверждается только после сверки человеком (trust_sas_confirm).
        """
        request = request or {}
        addr = str(request.get("addr") or "").strip()
        method = str(request.get("method") or "words").strip()
        if not addr or ":" not in addr:
            return {"error": "Адрес не указан (ожидается ip:порт)"}
        try:
            result = mesh_client.sas_begin(addr, method=method)
        except mesh_channel.ChannelError as exc:
            return {"error": str(exc)}
        except Exception as exc:  # noqa: BLE001 - адрес мог умереть
            return {"error": f"SAS не начался: {exc}"}
        shown_svg = (result["shown"] if result["method"] == "icons"
                     else None)
        if result["method"] == "icons":
            shown = f"{len(result['shown'])} иконок"
        else:
            shown = " ".join(str(x) for x in result["shown"])
        with self._lock:
            self._sas_pending = {"pubkey": result["pubkey"], "addr": addr,
                                 "ts": time.time()}
        try:
            repo.peer_addr_add(self.db.conn, result["pubkey"], addr, "sas")
        except ValueError:
            pass                            # кривой ключ - не валить сверку
        self._log(f"SAS[{result['method']}]: сверьте на устройстве "
                  f"собеседника ({addr}): {shown}")
        return {"ok": True, **result, "shown_svg": shown_svg}

    def trust_sas_confirm(self, request=None) -> dict:
        """Человек подтвердил совпадение слов - устройство verified."""
        request = request or {}
        pubkey = str(request.get("pubkey") or "").strip().lower()
        with self._lock:
            pending = dict(self._sas_pending or {})
        if not pending or pending.get("pubkey") != pubkey:
            return {"error": "Нет активной SAS-сверки с этим ключом - "
                             "начните заново («Подтвердить 12 слов»)"}
        if time.time() - pending.get("ts", 0.0) > 600:
            return {"error": "Сверка устарела (10 минут) - начните заново"}
        device = repo.truststore_verify(self.db.conn, pubkey, via="sas")
        with self._lock:
            self._sas_pending = None
        self._log(f"SAS: устройство {pubkey[:16]}… подтверждено сверкой "
                  "12 слов")
        self._strict_autoload(device)
        return {"ok": True, "device": device}

    def mesh_fetch_video(self, request=None) -> dict:
        """Восстановить файл у участников - путь восстановления из карточки.

        Та же честная механика, что в очереди (mesh.fetch.restore): манифесты
        -> стоп-лист/эталон -> перенос -> sha256 -> структура -> провенанс.
        """
        request = request or {}
        try:
            video_id = int(request.get("id") or 0)
        except (TypeError, ValueError):
            return {"error": "Видео не указано"}
        config = dict(self._current_settings())
        if not config.get("mesh_enabled"):
            return {"error": "Участие в mesh выключено в настройках "
                             "(секция Mesh)"}
        with self._lock:
            if self._mesh.get("running"):
                return {"error": "Запрос к участникам уже идёт"}
        conn = self.db.conn
        row = conn.execute(
            "SELECT id, remote_id, title, key, status, channel_id, "
            "target_storage_id FROM videos WHERE id=?", (video_id,)).fetchone()
        if row is None:
            return {"error": "Видео не найдено"}
        row = dict(row)
        if row["status"] in ("queued", "downloading"):
            return {"error": "Видео уже качается очередью"}
        if row["status"] == "downloaded":
            return {"error": "Файл уже скачан - проверяйте в «Целостности»"}
        storage, error = storages_mod.resolve_for_row(conn, row, config)
        if not storage:
            return {"error": error}
        # Повтор проверки в том же захвате, что и резерв (как catalog_restore):
        # между ранней проверкой выше и этим блоком мог вклиниться второй
        # запрос; без повтора оба стартовали бы и делили одно событие остановки.
        with self._lock:
            if self._mesh.get("running"):
                return {"error": "Запрос к участникам уже идёт"}
            self._mesh_stop.clear()
            self._mesh = {"running": True, "video_id": video_id,
                          "title": row.get("title") or "", "error": None,
                          "summary": None}
            self._claim_heavy("mesh")
        thread = threading.Thread(target=self._mesh_worker,
                                  args=(row, config, storage["path"]),
                                  name="omnistash-mesh-fetch", daemon=True)
        with self._lock:
            self._mesh_thread = thread
        thread.start()
        self._log(f"Mesh: запрос «{row.get('title')}» у участников "
                  f"(назначение: {storage['label']})")
        return {"ok": True, "title": row.get("title") or ""}

    def mesh_fetch_stop(self) -> dict:
        """Остановить идущий запрос (перенос проверяет stop на чанках)."""
        with self._lock:
            if not self._mesh.get("running"):
                return {"ok": False}
        self._mesh_stop.set()
        self._log("Mesh: запрос остановлен")
        return {"ok": True}

    def mesh_reject(self, request=None) -> dict:
        """«Файл оказался не тем»: стоп-лист + удаление негодной копии.

        Один клик из карточки (с подтверждением - там же): хеш уходит в
        стоп-лист, ключ-носитель запоминается как нарушитель (репутация),
        сам файл удаляется с диска, строка files остаётся с missing=1
        (хеш - для истории), статус становится «упавшее» - «Повторить
        упавшие» пойдёт с площадки, а не с участников.
        """
        request = request or {}
        try:
            video_id = int(request.get("id") or 0)
        except (TypeError, ValueError):
            return {"error": "Видео не указано"}
        conn = self.db.conn
        row = conn.execute(
            "SELECT id, title, status FROM videos WHERE id=?",
            (video_id,)).fetchone()
        if row is None:
            return {"error": "Видео не найдено"}
        if row["status"] != "downloaded":
            return {"error": "Отзыв возможен у скачанного файла "
                             "(сейчас статус: "
                             f"{row['status']})"}
        mesh = repo.mesh_file(conn, video_id)
        if mesh is None:
            return {"error": "Это не mesh-копия: отзыв относится только к "
                             "файлам, полученным от участников"}
        digest = mesh["hash"]
        if not digest:
            return {"error": "У файла нет sha256 - отзывать нечего"}
        if mesh["missing"]:
            return {"error": "Файл уже отсутствует на диске"}
        meta = mesh["meta"]
        peer = str(meta.get("peer") or "")
        # 1) стоп-лист: решение человека окончательно - хеш негоден,
        #    даже если удалять файл не выйдет (права, диск).
        try:
            mesh_feedback.ban(conn, digest, peer,
                              note="несовпадение после просмотра")
        except ValueError as exc:
            return {"error": str(exc)}
        # 2) сам негодный файл - с диска (иначе он останется «скачанным»).
        remove_note = ""
        path = str(mesh["path"] or "")
        if path:
            try:
                if os.path.exists(path):
                    os.remove(path)
                conn.execute("UPDATE files SET missing=1 WHERE path=?",
                             (path,))
            except OSError as exc:
                remove_note = (f"; сам файл удалить не удалось ({exc}) - "
                               "удалите вручную")
        repo.set_status(conn, [video_id], "failed")
        repo.set_last_error(
            conn, video_id,
            "негодная копия из mesh: хеш в стоп-листе - повторите с площадки"
            + remove_note)
        self._heavy_at = 0.0
        shown = str(digest)
        self._log(f"Mesh: «{row['title']}» отклонён - хеш "
                  f"{shown[:18]}… в стоп-листе"
                  + (f", носитель {peer[:12]}…" if peer else "")
                  + remove_note)
        return {"ok": True, "title": row["title"], "removed": not remove_note,
                "hash": shown}
