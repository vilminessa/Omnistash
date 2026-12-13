"""Домен serve: доступ по HTTPS: слушатель, привязка и согласие (SV-C).

Методы перенесены из класса Api (app/gui.py) без изменения тел:
Api наследует ServeMixin, поэтому имена и сигнатуры те же.
"""

from __future__ import annotations

import threading

from .. import i18n as i18n_mod
from .. import settings
from ..http import bind as serve_bind
from ..http import context as serve_context
from ..http import pair as serve_pair
from ..http import server as serve_http
from ..http import tokens as serve_tokens_mod
from ..mesh import firewall as mesh_firewall
from ..mesh import pacing as mesh_pacing

# Срок на снятие старого слушателя в цикле stop->build->start. Дольше ждать
# нечего: serve_forever просыпается каждые 0.1 с, остальное - авария.
SERVE_STOP_SECONDS = 5.0


class ServeMixin:
    """Доступ по HTTPS: слушатель, привязка и согласие (SV-C)."""

    def _serve_apply(self) -> None:
        """Поднять/остановить HTTPS-слушатель клиента (тот же процесс) под замком.

        Сервер не имеет своей базы и очереди: он вызывает тот же фасад `Api`,
        что окно, поэтому запись идёт теми же воркерами, что в окне. Флаг
        `serve_enabled` - согласие человека: без него слушатель не поднимается
        вовсе (наружу ничего не уходит). `serve_bind` выбирает адрес через
        `app/http/bind.py`: LAN, Tailscale и 0.0.0.0 требуют явного согласия
        `serve_expose_consent`, а 0.0.0.0 ещё и непустого allowlist. Отказ
        (согласия нет, адрес не найден, список битый) назван строкой в журнале,
        и слушатель остаётся на loopback - «не получилось наружу» не
        превращается в «включили наружу».

        Смена адреса, режима, allowlist, порта или лимитов = новый слушатель
        (адрес должен быть стабилен для клиента). Цикл stop->build->start
        целиком под одним замком: два одновременных вызова (окно и HTTP с
        server_config) не могут оставить старый слушатель живым рядом с
        новым или снять только что поднятый. Отказ старта (порт занят,
        TLS-материал не построен, файл токенов не читается) - строка в
        журнале с причиной, окно не падает.
        """
        with self._serve_lock:
            closing = getattr(self, "_closing", None)
            if closing is not None and closing.is_set():
                # Закрытие уже идёт: поднимать слушатель заново нельзя -
                # он пережил бы закрытие базы.
                return
            try:
                self._serve_apply_locked()
            except Exception as exc:  # noqa: BLE001 - окно не падает из-за слушателя
                # Ошибка не теряется: она в состоянии слушателя и в журнале,
                # а не превращается в «Api не построился» без причины.
                self._serve_listen_error = str(exc)
                self._log(f"Доступ по HTTPS: сбой применения настроек: {exc}")

    def _serve_apply_locked(self) -> None:
        """Тело _serve_apply: вызывается только под _serve_lock."""
        config = self._current_settings()
        want = bool(config.get("serve_enabled"))
        expose = serve_bind.resolve(config.get("serve_bind"),
                                    bool(config.get("serve_expose_consent")),
                                    config.get("serve_allowlist"))
        if expose["error"] and expose["error"] != self._serve_error:
            self._log(f"Доступ по HTTPS: {expose['error']}")
        self._serve_error = expose["error"]
        self._serve_mode = expose["mode"]
        self._serve_note = expose["note"]
        self._serve_allow = str(config.get("serve_allowlist") or "")
        port = int(config.get("serve_port") or 1001)
        limits = (mesh_pacing.mbit_to_bps(config.get("serve_rate_mbit")),
                  int(config.get("serve_watchers_max") or 0))
        target = (expose["address"], port, self._serve_mode,
                  self._serve_allow, limits)
        if target != self._serve_target:
            # Снимаем старый слушатель ВСЕГДА, даже если running ложно: после
            # неудачного start() мог остаться привязанный сокет без живого
            # потока, и новый start() упал бы на своём же порту.
            was_running = self._serve_server.running
            self._serve_server.stop(timeout=SERVE_STOP_SECONDS)
            if was_running:
                self._log("Доступ по HTTPS: перезапуск - изменился адрес, "
                          "режим, allowlist, порт или лимиты")
            self._serve_target = target
            # Старая причина отказа относится к старой цели: не выдаём её
            # за состояние нового слушателя.
            self._serve_listen_error = ""
            self._serve_server = self._build_serve_server(
                bind=expose["address"], port=port, limits=limits,
                mode=self._serve_mode, allow_text=self._serve_allow,
                note=self._serve_note)
            self._serve_bind, self._serve_port = expose["address"], port
            self._serve_limits = limits
            self._serve_dpi_hinted = False
        if not want:
            was_running = self._serve_server.running
            self._serve_server.stop(timeout=SERVE_STOP_SECONDS)
            self._serve_listen_error = ""
            if was_running:
                self._log("Доступ по HTTPS остановлен")
            return
        # Подсказка про зону перехвата DPI: тот же приём, что mesh-порт -
        # выключать программу не просим, говорим, что порт вне зоны.
        if not self._serve_dpi_hinted and mesh_firewall.in_dpi_zone(port):
            self._serve_dpi_hinted = True
            threading.Thread(target=self._serve_dpi_warn, args=(port,),
                             daemon=True,
                             name="omnistash-serve-dpi-hint").start()
        if not self._serve_server.running:
            try:
                self._serve_server.start()
            except Exception as exc:  # noqa: BLE001 - старта нет = наружу тихо
                self._serve_listen_error = str(exc)
                self._log(f"Доступ по HTTPS не поднят (порт {port}): {exc}")
                # Остаток неудачного старта (сокет/поток) не оставляем
                # следующему вызову в наследство.
                try:
                    self._serve_server.stop(timeout=SERVE_STOP_SECONDS)
                except Exception as stop_exc:  # noqa: BLE001 - уже отказ
                    self._log("Доступ по HTTPS: остаток слушателя не снят: "
                              f"{stop_exc}")
            else:
                if not self._serve_server.running:
                    # start() вернулся, а поток уже мёртв: «поднят» было бы
                    # враньём, как и молчание.
                    self._serve_listen_error = (
                        "слушатель не остался запущенным после start()")
                    self._log(f"Доступ по HTTPS не поднят (порт {port}): "
                              f"{self._serve_listen_error}")
                    try:
                        self._serve_server.stop(timeout=SERVE_STOP_SECONDS)
                    except Exception as stop_exc:  # noqa: BLE001 - уже отказ
                        self._log("Доступ по HTTPS: остаток слушателя не "
                                  f"снят: {stop_exc}")
                else:
                    self._serve_listen_error = ""
                    try:
                        keys = self._serve_server.tokens_state().get("count", 0)
                    except Exception as exc:  # noqa: BLE001 - подъём состоялся
                        keys = "?"
                        self._log(f"Доступ по HTTPS: ключи не прочитаны: {exc}")
                    self._log(f"Доступ по HTTPS поднят: "
                              f"{self._serve_server.base_url()} (TLS, слушает "
                              f"{self._serve_bind}, режим {self._serve_mode}; "
                              f"права на ключе, ключей: {keys})")
                    if self._serve_server.pairing is None:
                        self._log("Привязка не работает: реестр ключей не "
                                  "открыт - код привязки не выдаётся")

    def _serve_store(self) -> serve_tokens_mod.TokenStore | None:
        """Реестр ключей доступа (DPAPI). None - файл не открылся: причина в журнале."""
        if self._serve_tokens is not None:
            return self._serve_tokens
        try:
            self._serve_tokens = serve_tokens_mod.TokenStore()
        except Exception as exc:  # noqa: BLE001 - окно не падает из-за реестра
            self._log(f"Реестр ключей доступа не открыт: {exc}")
            return None
        return self._serve_tokens

    def _serve_pairing(self) -> serve_pair.Pairing | None:
        """Реестр кодов привязки (S6): нужен и окну, и слушателю один и тот же.

        Ключ выдаётся из того же реестра токенов, который читает слушатель,
        поэтому привязка не «живёт отдельно» от прав: снятый код и выданный
        ключ видны одному человеку в одном журнале.
        """
        store = self._serve_store()
        if store is None:
            return None
        if self._pairing is None:
            self._pairing = serve_pair.Pairing(store, log=self._log)
        return self._pairing

    def _build_serve_server(self, *, bind: str, port: int, limits: tuple,
                            mode: str, allow_text: str, note: str):
        """Собрать слушателя с текущим реестром ключей и кодов привязки."""
        return serve_http.ServeServer(
            self, bind=bind, port=port, rate_bps=limits[0],
            watchers_max=limits[1], log=self._log,
            settings=self._current_settings, language=self._ui_language,
            mode=mode, allow_text=allow_text, note=note,
            tokens=self._serve_store(), pairing=self._serve_pairing())

    def _serve_dpi_warn(self, port: int) -> None:
        """Порт HTTPS в зоне перехвата DPI? Сказать честно, не мешая."""
        try:
            if mesh_firewall.dpi_running():
                self._log(
                    f"Совместимость: обнаружен DPI-перехватчик "
                    f"(zapret/winws), а порт HTTPS {port} - в зоне их "
                    "перехвата (1024-65535/80/443). Выключать программу "
                    "НЕ нужно: либо смените порт на 1001 (вне зоны, настройка "
                    "«Порт HTTP-сервера клиента»), либо добавьте его в "
                    "исключения её конфига.")
        except Exception:  # noqa: BLE001 - подсказка не должна валить
            pass

    def _invalidate_hls(self, video_ids, reason: str) -> None:
        """Сбросить HLS-кеш строк: дорожка, из которой он построен, изменилась.

        Кеш - производные байты (перекладка в MPEG-TS), а не источник: перенос
        между хранилищами, переупаковка по шаблону, перепривязка файла или
        удаление строки делают старые сегменты негодными. Новый запрос клиента
        перекладет заново по новой сигнатуре файла (http.hls.ready), поэтому
        здесь только сброс - без перекладки в фоне. Молчание о сбросе не
        «выдумывает» работу: строка в журнале появляется, когда кеш был.
        """
        for value in video_ids or []:
            try:
                key = int(value)
            except (TypeError, ValueError):
                continue
            if key <= 0:
                continue
            serve_http.hls.invalidate(key, reason, log=self._log)
            # Сессии плеера этого видео снимаем сразу: держать слот зрителя
            # для строки, которой уже нет, - это враньё про лимит.
            self._serve_server.drop_video(key)

    def _serve_state(self) -> dict:
        """Состояние доступа по HTTPS (приватное: публичную цель не изобретаем).

        Нужен `--serve` и журналу: человек видит, поднят ли слушатель, где он
        слушает и сколько ключей живёт. Значений токенов здесь нет - только
        метки и скоупы (`Token.public`).
        """
        config = self._current_settings()
        running = self._serve_server.running
        state = self._serve_server.tokens_state()
        return {
            "enabled": bool(config.get("serve_enabled")),
            "running": running,
            "url": self._serve_server.base_url() if running else "",
            "bind": self._serve_bind,
            # Фактический порт поднятого слушателя: занятый настроенный порт
            # уступает свободному (ServeServer._open_server), и окно/сводка
            # должны называть тот, куда действительно можно войти.
            "port": self._serve_server.port,
            "rate_mbit": int(config.get("serve_rate_mbit") or 0),
            "watchers_max": int(config.get("serve_watchers_max") or 0),
            "tokens": state.get("tokens") or [],
            "count": int(state.get("count") or 0),
            "error": state.get("error") or "",
        }

    def serve_state(self, request=None) -> dict:
        """Что открыто наружу: режим, адрес, согласие, ключи и коды привязки.

        Право `server_config`: снимок показывает метки ключей и скоупы, но ни
        значений токенов, ни значений кодов привязки (их отдаёт только окно).
        Отказ выбора режима (`problem`) читается подписью bind.resolve:
        «согласия нет», «адрес не найден», «allowlist битый» - не молчание.
        """
        config = self._current_settings()
        state = self._serve_state()
        state.update({
            "mode": self._serve_mode,
            "note": self._serve_note,
            "problem": self._serve_error,
            # Отказ bind/start (порт занят, TLS): конкретная причина, а не
            # молчание; пусто - слушатель поднялся или ещё не пробовал.
            "listen_error": self._serve_listen_error,
            "consent": bool(config.get("serve_expose_consent")),
            "allowlist": self._serve_allow,
            "pair_scope": str(config.get("serve_pair_scope") or "viewer"),
            "pair_minutes": int(config.get("serve_pair_minutes") or 3),
        })
        pairing = self._serve_pairing()
        if pairing is None:
            state["pairing"] = {
                "active": 0, "expires_at": 0.0, "scopes": [], "wrong_attempts": 0,
                "error": i18n_mod.t("pair.store_none", "ru"),
            }
        else:
            info = pairing.state()
            info["wrong_attempts"] = pairing.attempt_total()
            state["pairing"] = info
        return state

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
        if not serve_context.server_side():
            return {"error": i18n_mod.t("http.pair_code_local", "ru"),
                    "code": "window"}
        if not self._serve_server.running:
            return {"error": i18n_mod.t("http.pair_listener_down", "ru"),
                    "code": "pairing"}
        pairing = self._serve_pairing()
        if pairing is None:
            return {"error": i18n_mod.t("http.pair_no_code", "ru"),
                    "code": "tokens"}
        config = self._current_settings()
        fmt = str((request or {}).get("format") or "digits")
        try:
            shown = pairing.begin(config.get("serve_pair_scope") or "viewer",
                                  int(config.get("serve_pair_minutes") or 3), fmt)
        except ValueError as exc:
            # Битый пресет или формат: причина названа, «код показан» нет.
            return {"error": str(exc), "code": "pairing"}
        self._serve_code_shown = shown["format"]
        return shown

    def serve_pair_status(self, request=None) -> dict:
        """Сколько кодов привязки активно и сколько было неверных попыток.

        Значений кодов здесь нет: активный код и срок чтения, а код показывает
        окно (`serve_pair_begin`). Перебор ограничен: attempts - сумма по всем
        адресам, сами адреса в снимок не уходят.
        """
        pairing = self._serve_pairing()
        if pairing is None:
            return {"ok": True, "active": 0, "expires_at": 0.0, "scopes": [],
                    "wrong_attempts": 0,
                    "error": i18n_mod.t("pair.store_none", "ru")}
        info = pairing.state()
        info["wrong_attempts"] = pairing.attempt_total()
        info["ok"] = True
        return info

    def serve_token_revoke(self, request=None) -> dict:
        """Отозвать ключ доступа по его метке-id (не по значению токена)."""
        store = self._serve_store()
        if store is None:
            return {"error": i18n_mod.t("tokens.store_none", "ru"),
                    "code": "tokens"}
        ident = str((request or {}).get("id") or "")
        if not ident:
            return {"error": i18n_mod.t("http.tokens_absent", "ru"),
                    "code": "tokens"}
        if not store.revoke(ident):
            # False - такого ключа нет: «отозван» был бы враньём.
            return {"error": i18n_mod.t("http.tokens_absent", "ru"),
                    "code": "tokens"}
        self._log(f"Доступ по HTTPS: {i18n_mod.t('http.tokens_revoked', 'ru')} "
                  f"(ключ {ident})")
        # Сессии и слоты зрителей, выданные этим ключом, снять нельзя по id
        # ключа (зрители считаются по видео и адресу); право снимается
        # сразу: verify больше не найдёт значение.
        return {"ok": True, "revoked": ident, "tokens": store.list(),
                "count": store.count()}

    def serve_consent_accept(self, request=None) -> dict:
        """Согласие «что уходит наружу» принимает человек у сервера (§7).

        С чужого адреса по HTTP отказано с причиной: удалённый клиент с
        `server_config` не должен решать, что отдаётся наружу с этого
        компьютера. «У сервера» - процесс сервера или loopback с
        `server_config` (карточка доступа локального окна - волна W3).
        Диалог называет список передаваемого; при отказе настройка
        возвращается в «не принято» и слушатель остаётся на loopback.
        """
        if not serve_context.server_side():
            return {"error": i18n_mod.t("http.expose_consent", "ru"),
                    "code": "window"}
        accept = bool((request or {}).get("accept"))
        settings.set_value("serve_expose_consent", accept)
        with self._lock:
            self._settings_rev += 1
            self._settings_cache.clear()
        settings.reload_if_changed(self._settings_cache)
        self._log("Согласие «что уходит наружу»: "
                  + ("принято - слушатель выходит наружу по выбранному режиму"
                     if accept else
                     "не принято - доступ наружу не включается, слушатель "
                     "остаётся на этом компьютере"))
        self._serve_apply()
        state = self._serve_state()
        return {"ok": True, "consent": accept, "serve": state,
                "problem": self._serve_error,
                "settings": settings.as_public(self._current_settings()),
                "settings_rev": self._settings_rev}
