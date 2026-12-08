"""Домен legal: юридические факты и взрослая вкладка (LEG/M15).

Методы перенесены из класса Api (app/gui.py) без изменения тел:
Api наследует LegalMixin, поэтому имена и сигнатуры те же.
"""

from __future__ import annotations

from .. import i18n as i18n_mod
from .. import legal as legal_mod


class LegalMixin:
    """Юридические факты и взрослая вкладка (LEG/M15)."""

    def legal_state(self, request=None) -> dict:
        """Факты согласий человека (LEG-1/LEG-3): принимались ли правила
        и предупреждение о передаче файлов другим лицам."""
        return {"ok": True, **legal_mod.state()}

    def adult_tab(self, request=None) -> dict:
        """Доступ к вкладке взрослой площадки (M15) - только для UI.

        Вкладка видна ТОЛЬКО при обоих условиях: факт «мне есть 18»
        (app/legal.py, фиксируется датой согласия) И включённый флаг
        настройки. Флаг сам по себе доступа не даёт. Здесь нет ни имени
        площадки, ни её доменов: подпись нейтральная. Гейты 18+
        (add_start, массовые операции, каталог площадки) от этого не
        меняются - метод только сообщает, что рисовать в вкладках.
        """
        language = self._ui_language()
        confirmed = bool(legal_mod.state().get("adult_ok"))
        shown = bool(self._current_settings().get("show_adult_tab"))
        return {"ok": True, "confirmed": confirmed, "shown": shown,
                "visible": bool(confirmed and shown),
                "label": i18n_mod.adult_site_name(language)}

    def adult_tab_show(self, request=None) -> dict:
        """Разрешить вкладку взрослой площадки (флаг настройки).

        Без подтверждения 18+ - отказ: флаг не обходит и не ослабляет
        возрастные гейты. Подтверждение остаётся фактом человека
        (app/legal.py), а не «молчаливой» настройкой.
        """
        confirmed = bool(legal_mod.state().get("adult_ok"))
        if not confirmed:
            self._log("Вкладка взрослой площадки не открыта: подтверждения "
                      "18+ нет")
            return {"ok": False, "error": "Нужно подтверждение 18+",
                    "confirmed": False, "visible": False}
        saved = self.save_setting({"key": "show_adult_tab", "value": True})
        if saved.get("error"):
            return saved
        return {"ok": True, "confirmed": True, "shown": True,
                "visible": True,
                "label": i18n_mod.adult_site_name(self._ui_language()),
                **saved}

    def adult_tab_hide(self, request=None) -> dict:
        """Скрыть вкладку взрослой площадки (флаг выключается).

        Подтверждение 18+ при этом НЕ снимается: это про видимость
        вкладки, а не про согласие; возрастные гейты остаются.
        """
        saved = self.save_setting({"key": "show_adult_tab", "value": False})
        if saved.get("error"):
            return saved
        return {"ok": True, "confirmed": bool(
            legal_mod.state().get("adult_ok")), "shown": False,
            "visible": False, **saved}
