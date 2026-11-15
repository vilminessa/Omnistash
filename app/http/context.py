"""Что сейчас вызывает Api: человек у сервера или HTTP-клиент (docs/SERVER-CLIENT.md §2, §7).

Разделение нужно для честных границ: согласие «что уходит наружу» и значение
кода привязки решает только человек у сервера, а не удалённый клиент, у
которого есть право server_config. С 09.11.2026 pywebview-окна нет:
«серверная сторона» - это процесс сервера (вызов не по HTTP) или HTTP с
адреса loopback этой машины и правом `server_config` (локальное Flutter-окно
или браузер у сервера). Поток HTTP-запроса помечается обработчиком на время
вызова метода и несёт адрес клиента и скоупы ключа: метод различает
«человек у сервера» и «чужий адрес» и отказывает по HTTP подписью, а не
выполняет действие чужому клиенту - молчания нет ни там, ни там.
"""

from __future__ import annotations

import contextlib
import threading

_local = threading.local()
LOOPBACK = ("127.0.0.1", "::1")


def is_http() -> bool:
    """Вызов пришёл по HTTP (не из процесса сервера)."""
    return bool(getattr(_local, "http", False))


def call_peer() -> str:
    """Адрес клиента на время HTTP-вызова ("" вне HTTP)."""
    return str(getattr(_local, "peer", "") or "")


def call_scopes() -> tuple:
    """Скоупы ключа, которым пришёл HTTP-вызов (пусто вне HTTP)."""
    return tuple(getattr(_local, "scopes", ()) or ())


def server_side() -> bool:
    """Решает человек у сервера (§5, §7): вызов из процесса сервера или
    HTTP с loopback этой машины и правом `server_config`. Чужий адрес по
    HTTP - False: право server_config удалённого ключа не даёт решать,
    что уходит наружу и кому показан код привязки."""
    if not is_http():
        return True
    return call_peer() in LOOPBACK and "server_config" in call_scopes()


@contextlib.contextmanager
def http_call(peer: str = "", scopes=()):
    """Помечает текущий поток как HTTP-вызов на время диспетчера.

    `peer` - адрес клиента (из обработчика), `scopes` - скоупы проверенного
    ключа: границы «человек у сервера / чужий клиент» решаются по ним, а не
    по одному флагу HTTP (иначе операторский ключ с чужого адреса решал бы,
    что отдаётся наружу)."""
    previous = (getattr(_local, "http", False), getattr(_local, "peer", ""),
                getattr(_local, "scopes", ()))
    _local.http = True
    _local.peer = str(peer or "")
    _local.scopes = tuple(scopes or ())
    try:
        yield
    finally:
        _local.http, _local.peer, _local.scopes = previous
