"""Домен mesh_catalog: каталоги участников: обновление, восстановление, забвение (B3).

Методы перенесены из класса Api (app/gui.py) без изменения тел:
Api наследует MeshCatalogMixin, поэтому имена и сигнатуры те же.
"""

from __future__ import annotations

import threading

from .. import repo
from .. import storages as storages_mod
from ..mesh import client as mesh_client
from ..mesh import fetch as mesh_fetch
from ..mesh import identity as mesh_identity
from ..mesh import pacing as mesh_pacing
from ..paths import profile_dir


class MeshCatalogMixin:
    """Каталоги участников: обновление, восстановление, забвение (B3)."""

    def _catalog_addresses(self) -> list[tuple[str, str | None]]:
        """[(addr, ожидаемый ключ)] из mesh_peers и устройств truststore.

        Для устройств адрес берётся с ключом (канал обязан открыться
        именно им); отозванные устройства каталогов не опрашиваются.
        """
        out: list[tuple[str, str | None]] = []
        seen: set[str] = set()
        config = dict(self._current_settings())
        for entry in str(config.get("mesh_peers") or "") \
                .replace(";", ",").split(","):
            entry = entry.strip()
            if not entry:
                continue
            addr, _, expect = entry.partition("@")
            addr = addr.strip()
            if not addr or addr in seen:
                continue
            seen.add(addr)
            out.append((addr, expect.strip().lower() or None))
        for device in repo.truststore_list(self.db.conn):
            addr = str(device.get("last_addr") or "")
            if addr and addr not in seen and device["status"] != "revoked":
                seen.add(addr)
                out.append((addr, device["pubkey"]))
        # mDNS-находки (B4): адрес есть, ключ пока нет - без ожидания
        with self._lock:
            mdns_addrs = [f"{addr}:{info['port']}"
                          for addr, info in self._mdns_found.items()]
        for addr in mdns_addrs:
            if addr not in seen:
                seen.add(addr)
                out.append((addr, None))
        return out

    def catalog_refresh(self, request=None) -> dict:
        """Обновить зеркала каталогов у участников (B3).

        Подпись каталога и ключ канала сверяются в mesh.client; здесь -
        применение LWW-зеркала (версии строк сравниваются только внутри
        одного узла) и журнал по каждому адресату.
        """
        config = dict(self._current_settings())
        if not config.get("mesh_enabled"):
            return {"error": "Участие в mesh выключено в настройках "
                             "(секция Mesh)"}
        pairs = self._catalog_addresses()
        if not pairs:
            return {"error": "Нет адресов участников: добавьте "
                             "mesh_peers в настройках Mesh или проверьте "
                             "адрес устройства"}
        expects = {addr: key for addr, key in pairs if key}
        errors: dict[str, str] = {}
        try:
            found = mesh_client.collect_catalogs([a for a, _k in pairs],
                                                 expects=expects or None,
                                                 errors=errors)
        except Exception as exc:  # noqa: BLE001 - сбой не должен ронять окно
            return {"error": f"Каталоги не получены: {exc}"}
        summary = []
        for addr, pubkey, entries, generated_at in found:
            stats = repo.catalog_apply(self.db.conn, pubkey, entries,
                                       addr=addr, generated_at=generated_at)
            # Автор каталога - устройство: запомнить адрес не помешает
            # (решения человека не переписываются - см. truststore_add).
            repo.truststore_add(self.db.conn, pubkey, addr=addr)
            try:
                repo.peer_addr_add(self.db.conn, pubkey, addr, "catalog")
            except ValueError:
                pass                        # кривой ключ - не валить
            summary.append({"addr": addr, "pubkey": pubkey,
                            "fingerprint": mesh_identity.fingerprint(pubkey),
                            **stats})
            self._log(f"Mesh: каталог {addr} ({len(entries)} строк): "
                      f"+{stats['added']} ~{stats['updated']} "
                      f"-{stats['removed']}"
                      + (" [старый снимок - пропущен]"
                         if stats.get("stale") else ""))
        if not summary:
            if errors:
                detail = "; ".join(f"{addr}: {reason}"
                                   for addr, reason in errors.items())
                return {"error": f"Каталоги не получены: {detail}"}
            return {"error": "Ни один участник не ответил каталогом "
                             "(адреса недоступны или старая версия) - "
                             "см. журнал"}
        result = {"ok": True, "fetched": summary}
        if errors:
            result["failed"] = [{"addr": addr, "reason": reason}
                                for addr, reason in errors.items()]
        return result

    def catalog_list(self, request=None) -> dict:
        """Зеркало для диалога: строки с автором и признаком «есть у меня»."""
        request = request or {}
        rows = repo.catalog_list(self.db.conn,
                                 query=str(request.get("query") or ""),
                                 limit=int(request.get("limit") or 200))
        for row in rows:
            own = repo.catalog_own(self.db.conn, row["remote_id"])
            row["own_id"] = own["id"] if own else None
            row["own_status"] = own["status"] if own else None
        return {"ok": True, "rows": rows,
                "origins": repo.catalog_origins(self.db.conn)}

    def catalog_restore(self, request=None) -> dict:
        """Восстановить файл строки из каталога участника (mesh.fetch).

        Только по СВОЕЙ строке - продуктовое правило: чужие метаданные не
        принимаются, сверять нечего. Канал привязывается ключом автора
        каталога (mesh_peers = addr@origin): запрос уйдёт только по
        подтверждённой личности.
        """
        request = request or {}
        remote_id = str(request.get("remote_id") or "")
        origin = str(request.get("origin") or "")
        addr = str(request.get("addr") or "")
        if not remote_id or not origin or not addr:
            return {"error": "Не указаны строка, устройство и адрес"}
        own = repo.catalog_own(self.db.conn, remote_id)
        if not own:
            return {"error": "Такой строки нет в вашем индексе: сначала "
                             "добавьте источник и синхронизируйте его"}
        config = dict(self._current_settings())
        if not config.get("mesh_enabled"):
            return {"error": "Участие в mesh выключено в настройках "
                             "(секция Mesh)"}
        with self._lock:
            if self._mesh.get("running"):
                return {"error": "Запрос к участникам уже идёт"}
        if own["status"] in ("queued", "downloading"):
            return {"error": "Видео уже качается очередью"}
        if own["status"] == "downloaded":
            return {"error": "Файл уже скачан - проверяйте в «Целостности»"}
        conn = self.db.conn
        row = dict(conn.execute(
            "SELECT id, remote_id, title, key, status, channel_id, "
            "target_storage_id FROM videos WHERE id=?",
            (own["id"],)).fetchone())
        storage, error = storages_mod.resolve_for_row(conn, row, config)
        if not storage:
            return {"error": error}
        config["mesh_peers"] = f"{addr}@{origin}"
        # Проверка и резерв - один захват: между ранней проверкой выше и
        # этим блоком мог вклиниться второй запрос; без повтора оба
        # стартовали бы и делили одно событие остановки.
        with self._lock:
            if self._mesh.get("running"):
                return {"error": "Запрос к участникам уже идёт"}
            self._mesh_stop.clear()
            self._mesh = {"running": True, "video_id": row["id"],
                          "title": row.get("title") or "", "error": None,
                          "summary": None}
            self._claim_heavy("mesh")
        thread = threading.Thread(target=self._mesh_worker,
                                  args=(row, config, storage["path"]),
                                  name="omnistash-catalog-fetch", daemon=True)
        with self._lock:
            self._mesh_thread = thread
        thread.start()
        self._log(f"Mesh: восстановление из каталога {addr[:24]}… "
                  f"«{row.get('title')}» (назначение: {storage['label']})")
        return {"ok": True, "title": row.get("title") or ""}

    def catalog_restore_friend(self, request=None) -> dict:
        """Забрать файл у друга по ЧУЖОЙ строке (этап 2.1, §6(б)).

        Строка в индекс НЕ заводится (правило B3 остаётся): файл
        ложится с пофайловым провенансом origin=friend; хеш - из
        подписанного манифеста автора каталога, sha256 сверяется.
        """
        request = request or {}
        remote_id = str(request.get("remote_id") or "")
        origin = str(request.get("origin") or "")
        addr = str(request.get("addr") or "")
        title = str(request.get("title") or remote_id)
        if not remote_id or not origin or not addr:
            return {"error": "Не указаны строка, устройство и адрес"}
        if repo.catalog_own(self.db.conn, remote_id):
            return {"error": "Строка есть в вашем индексе - "
                             "пользуйтесь обычным восстановлением"}
        config = dict(self._current_settings())
        if not config.get("mesh_enabled"):
            return {"error": "Участие в mesh выключено в настройках "
                             "(секция Mesh)"}
        with self._lock:
            if self._mesh.get("running"):
                return {"error": "Запрос к участникам уже идёт"}
        dest = str(config.get("dest_dir") or profile_dir())
        # Повтор проверки в том же захвате, что и резерв (см. catalog_restore):
        # ранняя проверка выше - быстрый отказ, а не гарантия.
        with self._lock:
            if self._mesh.get("running"):
                return {"error": "Запрос к участникам уже идёт"}
            self._mesh_stop.clear()
            self._mesh = {"running": True, "video_id": None, "title": title,
                          "error": None, "summary": None}
            self._claim_heavy("mesh")

        def work() -> None:
            try:
                ok = mesh_fetch.restore_friend(
                    self.db.conn,
                    {"remote_id": remote_id, "origin": origin,
                     "title": title}, addr, dest,
                    log=self._log, stop=self._mesh_stop,
                    max_bytes=mesh_pacing.mb_to_bytes(
                        config.get("mesh_max_mb")),
                    rate_bps=mesh_pacing.mbit_to_bps(
                        config.get("mesh_rate_mbit")))
                summary = ("Файл забран у друга (пометка origin=friend)"
                           if ok else "Забор у друга не удался")
                with self._lock:
                    self._mesh.update(running=False, summary=summary,
                                      error=None if ok else summary)
                    self._release_heavy("mesh")
            except Exception as exc:  # noqa: BLE001 - воркер не валит
                self._log(f"Mesh: забор у друга упал: {exc}")
                with self._lock:
                    self._mesh.update(running=False, error=str(exc),
                                      summary=f"Ошибка: {exc}")
                    self._release_heavy("mesh")

        thread = threading.Thread(target=work, name="omnistash-friend-fetch",
                                  daemon=True)
        with self._lock:
            self._mesh_thread = thread
        thread.start()
        self._log(f"Mesh: забор чужой строки у друга {addr[:24]}… "
                  f"«{title}» (origin=friend, назначение: {dest})")
        return {"ok": True, "title": title}

    def catalog_forget(self, request=None) -> dict:
        """Забыть зеркало участника (строки уходят, устройства не трогаются)."""
        request = request or {}
        try:
            removed = repo.catalog_clear(self.db.conn,
                                         str(request.get("origin") or ""))
        except ValueError as exc:
            return {"error": str(exc)}
        return {"ok": True, "removed": removed}
