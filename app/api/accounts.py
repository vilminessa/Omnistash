"""Домен accounts: аккаунты, OAuth и Data API.

Методы перенесены из класса Api (app/gui.py) без изменения тел:
Api наследует AccountsMixin, поэтому имена и сигнатуры те же.
"""

from __future__ import annotations

from pathlib import Path
import threading

from .. import data_api
from .. import google_auth
from .. import oauth
from .. import settings
from .. import sources
from ..util import clean_text


class AccountsMixin:
    """Аккаунты, OAuth и Data API."""

    def account_import(self, request=None) -> dict:
        """Импорт cookies.txt (Netscape) -> новый аккаунт.

        Окна диалога больше нет (переложение запуска 09.11.2026): куки
        приходят в запросе - содержимое файла (`text`) или путь на машине
        сервера (`path` - локальный вызов человека у сервера). Отсутствие
        содержимого названо причиной: молчания и выдуманного аккаунта нет.
        """
        req = request or {}
        text = str(req.get("text") or "")
        if not text.strip():
            path = str(req.get("path") or "").strip()
            if not path:
                return {"error": "Куки не переданы: передайте содержимое "
                                 "cookies.txt (text) или путь файла на машине "
                                 "сервера (path)"}
            try:
                text = Path(path).read_text(encoding="utf-8", errors="replace")
            except OSError as exc:
                self._log(f"Импорт cookies.txt: файл не прочитан - {exc}")
                return {"error": f"Файл кук не прочитан: {exc}"}
        try:
            account = google_auth.create_account_from_text(text)
        except (OSError, RuntimeError, ValueError) as exc:
            with self._lock:
                self._account_note = f"Импорт не удался: {exc}"
            self._log(f"Импорт cookies.txt: {exc}")
            return {"error": str(exc)}
        settings.set_value("google_account_label", "")
        settings.set_value("google_account_since", "")
        with self._lock:
            self._account_note = (f"Аккаунт добавлен: {account['label']} - "
                                  "привяжите его к источнику")
        self._log(f"Аккаунт Google добавлен из файла: {account['label']} "
                  f"(id {account['id']})")
        return {"ok": True, "account": account}

    def account_forget(self, request=None) -> dict:
        """Забыть аккаунт: удалить копию кук и запись реестра."""
        account_id = str((request or {}).get("id") or "")
        if not account_id:
            return {"error": "Не указан аккаунт"}
        result = google_auth.remove_account(account_id)
        with self._lock:
            self._account_note = ("Аккаунт забыт" if result.get("removed")
                                  else "Аккаунт забыт (копии и так не было)")
        self._log(f"Аккаунт Google забыт: {account_id}")
        return {"ok": True, "removed": bool(result.get("removed"))}

    def _oauth_state(self) -> dict:
        """Состояние OAuth-цикла: lazily - чтобы не править __init__."""
        state = getattr(self, "_oauth", None)
        if state is None:
            state = {"phase": "idle", "url": "", "error": None, "reason": ""}
            self._oauth = state
        return state

    def oauth_start(self, request=None) -> dict:
        """Начать OAuth-вход (installed app + PKCE + loopback 127.0.0.1).
        client_id - публичный из настройки «OAuth client_id» (или из request),
        client_secret нет нигде. Окно не ждёт: цикл идёт в своём потоке,
        отказ виден в oauth_status и в журнале."""
        cfg = self._current_settings()
        client_id = str((request or {}).get("client_id")
                        or cfg.get("oauth_client_id") or "").strip()
        if not client_id:
            return {"error": "Не задано OAuth client_id: настройка "
                             "«OAuth client_id» (публичный client_id "
                             "desktop-приложения)"}
        state = self._oauth_state()
        if state.get("phase") in ("waiting", "exchanging"):
            return {"error": "Вход уже идёт: дождитесь окончания или "
                             "«Забыть вход»"}
        state.update({"phase": "waiting", "url": "", "error": None,
                      "reason": "Запуск OAuth-цикла"})
        thread = threading.Thread(target=self._oauth_worker,
                                  args=(client_id, state), daemon=True,
                                  name="omnistash-oauth")
        with self._lock:
            self._oauth_thread = thread
        thread.start()
        return {"ok": True}

    def _oauth_worker(self, client_id: str, state: dict) -> None:
        """run_flow не бросает наружу: отказ - {"ok": False} с подсказкой."""
        result = oauth.run_flow(client_id, state=state, log=self._log)
        if result.get("ok"):
            self._log("OAuth: вход выполнен, refresh-токен сохранён "
                      "в профиле (DPAPI)")
        else:
            self._log(f"OAuth: вход не выполнен - {result.get('error')}")

    def oauth_status(self) -> dict:
        """Состояние OAuth для UI: фаза цикла + configured/signed_in из
        oauth.status (значения токенов и client_id не возвращаются)."""
        state = dict(self._oauth_state())
        info = oauth.status(self._current_settings())
        return {"phase": state.get("phase"), "url": state.get("url") or "",
                "reason": state.get("reason") or "",
                "error": state.get("error"), **info}

    def oauth_forget(self) -> dict:
        """Забыть OAuth-вход: best effort отзыв refresh-токена у Google, затем
        удаление из профиля. Отказ сети не мешает локальному удалению: причина
        честно видна в ответе и журнале (значения токенов не пишутся)."""
        result = oauth.forget()
        state = self._oauth_state()
        state.update({"phase": "idle", "error": None,
                      "reason": "Вход забыт (токены удалены из профиля)"})
        if result.get("revoked"):
            self._log("OAuth: вход забыт, refresh-токен отозван у Google, "
                      "сохранённые токены удалены из профиля")
        else:
            self._log("OAuth: вход забыт локально; отзыв у Google не выполнен "
                      f"({result.get('reason') or 'причина неизвестна'})")
        return {"ok": True, "removed": bool(result.get("removed")),
                "revoked": bool(result.get("revoked")),
                "reason": result.get("reason") or ""}

    def data_api_status(self) -> dict:
        """Состояние Data API: флаги наличия ключа/входа, значения молчат."""
        return data_api.status(self._current_settings())

    def data_api_meta(self, request=None) -> dict:
        """Метаданные одиночного видео: Data API (если включён и настроен),
        после отказа/не настройки - обычный скрейп. Ничего не пишет в базу:
        честный dict с источником метаданных и причиной отката."""
        url = str((request or {}).get("url") or "").strip()
        if not url:
            return {"error": "Не указана ссылка видео"}
        cfg = self._current_settings()
        try:
            result = data_api.meta(url, cfg, log=self._log)
        except sources.FetchError as exc:
            return {"error": clean_text(exc), "kind": exc.kind}
        except Exception as exc:  # noqa: BLE001 - кривой ответ не роняет окно
            return {"error": clean_text(exc), "kind": "network"}
        return {"ok": True, "source": result["source"],
                "video": result["video"],
                "api_error": result.get("api_error"),
                "api_kind": result.get("api_kind")}
