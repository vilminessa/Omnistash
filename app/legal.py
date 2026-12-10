"""Юридические согласия человека (LEG-1/LEG-3): датированный факт.

Сознательно отдельный файл, а НЕ settings: схема настроек - это UI-форма,
а факт «человек явно нажал Принять» (когда именно) - запись для
юридической рамки (ACCEPTABLE_USE.md): она не должна вылезать в форму
настроек или путаться с прочими ключами.

Флаги:
  aup_accepted_at    - дата/время принятия правил (строка, пусто = нет);
  first_send_accepted - предупреждение «передаёте файл другому лицу»
                        принято (одноразово; mesh и wormhole);
  adult_ok            - подтверждение «мне есть 18» для возрастных
                        площадок (PH-ссылки; дата принятия);
  biometrics_ok       - явное согласие на биометрию (распознавание лиц;
                        дата принятия): без него лица не включаются;
  faces_enabled       - распознавание лиц включено. Живёт рядом с
                        согласием, а не в форме настроек: включение без
                        biometrics_ok запрещено API (faces_enable), а
                        выключение и удаление данных доступны удалённо.
"""

from __future__ import annotations

import time

from .paths import legal_path
from .util import read_json, write_json

_DEFAULTS = {"aup_accepted_at": "", "first_send_accepted": False,
             "adult_ok": "", "biometrics_ok": "", "faces_enabled": False}
_KEYS = tuple(_DEFAULTS)


def _read() -> dict:
    data = read_json(legal_path())
    if not isinstance(data, dict):
        return dict(_DEFAULTS)
    return {key: data.get(key, _DEFAULTS[key]) for key in _KEYS}


def _write(data: dict) -> None:
    path = legal_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    write_json(path, data, indent=1)


def state() -> dict:
    """Текущие факты согласий."""
    return _read()


def accept(*, aup: bool = False, first_send: bool = False,
           adult: bool = False, biometrics: bool = False) -> dict:
    """Зафиксировать согласия (вызывается только по явному действию
    человека из UI); возвращает свежее состояние.

    Даты пишутся ОДИН раз: повторные «Принятия» не откатывают
    исходный факт (юридически важен первый момент).
    """
    data = _read()
    stamp = time.strftime("%Y-%m-%dT%H:%M:%S")
    if aup and not data["aup_accepted_at"]:
        data["aup_accepted_at"] = stamp
    if adult and not data["adult_ok"]:
        data["adult_ok"] = stamp
    if biometrics and not data["biometrics_ok"]:
        data["biometrics_ok"] = stamp
    if first_send:
        data["first_send_accepted"] = True
    _write(data)
    return data


def set_faces_enabled(enabled: bool) -> dict:
    """Включить/выключить распознавание лиц; согласие не стирается.

    Это переключатель, а не отзыв факта: выключение не удаляет ни лиц,
    ни эмбеддинги, ни кропы и не откатывает дату biometrics_ok -
    удаление остаётся отдельным явным действием (по человеку или всё).
    Включение гейтит API faces_enable (машина сервера + согласие);
    здесь только запись состояния.
    """
    data = _read()
    data["faces_enabled"] = bool(enabled)
    _write(data)
    return data
