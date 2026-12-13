"""Права токена доступа (docs/SERVER-CLIENT.md §4).

Скоуп решает СЕРВЕР: клиент не может «попросить» то, что ему не выдано.
Список целей здесь - единственный источник правды по HTTP: тесты сверяют его
с фасадом `Api` (app/gui.py), с таблицей скоупов в документе и со списком
клиента (ui_src/app.js), поэтому цель не может исчезнуть из одного места и
остаться в другом (то же, что зеркало настроек держит для карточки).

Разделение прав - не «тонкий клиент»: клиент с полными скоупами делает всё,
что окно, кроме нативных диалогов; клиент с `read` + `watch` только смотрит.
"""

from __future__ import annotations

# Скоупы токена. `watch` - право только на байтовые маршруты (/media, /subs,
# /hls): методов Api он не требует, поэтому в SCOPE_OF его нет.
SCOPES = ("read", "watch", "queue", "mark", "sources", "mesh", "accounts",
          "server_config", "desktop")

# Цели, уходящие по HTTP: имя метода -> скоуп, который сервер требует.
SCOPE_OF: dict[str, str] = {
    # read: чтение библиотеки и diagnostics, ничего не меняет
    "adult_tab": "read", "collections_list": "read", "data_api_meta": "read",
    "data_api_status": "read", "duplicates": "read", "faces_status": "read",
    "get_face_thumbs": "read", "get_initial": "read",
    "get_avatar_history": "read",
    "get_channel_avatar": "read", "get_thumb": "read",
    "get_thumbs": "read", "get_video": "read",
    "language_list": "read", "legal_state": "read", "libraries_list": "read",
    "people_list": "read", "person_get": "read",
    "library_preview": "read", "list_videos": "read",
    "migrate_preview": "read", "platforms_list": "read", "poll": "read",
    "repack_preview": "read", "site_catalog": "read",
    "site_catalog_cancel": "read", "site_catalog_channels": "read",
    "site_catalog_clear": "read", "site_catalog_more": "read",
    "site_catalog_status": "read", "storage_preview_detach": "read",
    "storages_list": "read", "subtitles_status": "read",
    "tags_popular": "read", "theme_list": "read",
    "ui_texts": "read",

    # queue: добавление, очередь, закачка; включает подтверждение 18+
    "add_close": "queue", "add_confirm": "queue", "add_start": "queue",
    "bulk_download": "queue", "enqueue": "queue", "legal_accept": "queue",
    "queue_retry": "queue", "queue_start": "queue", "queue_stop": "queue",
    "repair_broken": "queue", "sync_queue_new": "queue",

    # mark: пометки строк - поля, рейтинг, локальные теги; имя/скрытие
    # человека и привязка лица - те же ручные пометки данных
    "bulk_rating": "mark", "bulk_tags": "mark", "face_assign": "mark",
    "face_unassign": "mark", "person_hide": "mark",
    "person_rename": "mark", "save_fields": "mark",

    # sources: хранилища, коллекции, скан, синк, перенос, целостность;
    # пересборка и ручные операции над людьми - тоже запись в индекс
    "bulk_collection": "sources", "bulk_remove_rows": "sources",
    "faces_disable": "sources", "faces_recluster": "sources",
    "faces_wipe_all": "sources",
    "person_delete": "sources", "person_merge": "sources",
    "person_split": "sources",
    "collection_create": "sources", "collection_delete": "sources",
    "collection_edit": "sources", "collection_rename": "sources",
    "dedupe_resolve": "sources", "library_create": "sources",
    "library_delete": "sources", "library_edit": "sources",
    "migrate_start": "sources",
    "migrate_stop": "sources", "rebind_file": "sources",
    "refresh_meta_start": "sources", "refresh_meta_stop": "sources",
    "repack_start": "sources", "repack_stop": "sources", "start_scan": "sources",
    "stop_scan": "sources", "storage_add": "sources", "storage_check": "sources",
    "storage_detach": "sources", "storage_enable": "sources",
    "storage_forget": "sources", "storage_restore": "sources",
    "storage_set_default": "sources", "storage_set_path": "sources",
    "subtitle_delete": "sources", "subtitle_generate_start": "sources",
    "subtitle_generate_stop": "sources", "subtitle_translate_start": "sources",
    "subtitle_translate_stop": "sources",
    "sync_start": "sources", "sync_stop": "sources", "verify_start": "sources",
    "verify_stop": "sources",

    # mesh: сеть участников, доверие, wormhole
    "catalog_forget": "mesh", "catalog_list": "mesh", "catalog_refresh": "mesh",
    "catalog_restore": "mesh", "catalog_restore_friend": "mesh",
    "device_doctor": "mesh", "mesh_fetch_stop": "mesh",
    "mesh_fetch_video": "mesh", "mesh_reject": "mesh",
    "mesh_request_video": "mesh", "nick_probe": "mesh", "nick_search": "mesh",
    "peer_profile": "mesh", "relay_cancel": "mesh",
    "relay_journal": "mesh", "trust_op": "mesh",
    "trust_sas_begin": "mesh", "trust_sas_confirm": "mesh",
    "wormhole_receive": "mesh",
    "wormhole_send": "mesh", "wormhole_status": "mesh",

    # accounts: аккаунты и OAuth без нативного окна: вход installed-app
    # (PKCE + loopback этой машины) открывает браузер на сервере и ждёт
    # возврат в своём потоке; импорт кук принимает содержимое в запросе.
    "account_forget": "accounts", "account_import": "accounts",
    "oauth_forget": "accounts", "oauth_start": "accounts",
    "oauth_status": "accounts",

    # server_config: настройки программы и установка инструментов
    "adult_tab_hide": "server_config", "adult_tab_show": "server_config",
    "faces_enable": "server_config",
    "faces_models_start": "server_config", "faces_models_stop": "server_config",
    "ffmpeg_start": "server_config", "ffmpeg_stop": "server_config",
    "rotate_log_file": "server_config", "subtitle_models_start": "server_config",
    "subtitle_models_stop": "server_config",
    "wormhole_setup": "server_config",
    "save_setting": "server_config",
    # S6: состояние доступа, ключи и привязка - право server_config. Значение
    # кода привязки и согласие наружу решаются только на сервере (WINDOW_ONLY).
    "serve_state": "server_config", "serve_pair_status": "server_config",
    "serve_token_revoke": "server_config",
    "serve_pair_begin": "server_config", "serve_consent_accept": "server_config",
}

# Цели, которые решает только человек у сервера (docs/SERVER-CLIENT.md §5, §7):
# значение одноразового кода привязки и согласие «что уходит наружу» не могут
# отдать или принять удалённые руки, даже с правом server_config. С
# переложением запуска (09.11.2026) «у сервера» = процесс сервера или HTTP с
# адреса loopback этой машины и правом server_config (app/http/context.py):
# локальное окно решает, чужий адрес отказывает второй раз подписью из
# WINDOW_REASON - молчания нет ни там, ни там.
WINDOW_ONLY = frozenset({"serve_pair_begin", "serve_consent_accept"})
WINDOW_REASON = {
    "serve_pair_begin": "http.pair_code_local",
    "serve_consent_accept": "http.expose_consent",
}

# Цели нативного окна (диалог папки, проводник, системный браузер, окно
# площадки, вход в окне, закрытие приложения): удалены из фасада Api с
# переложением запуска (09.11.2026 - окно программы на Flutter, окно сервера
# больше не поднимается). Список держится как честный отказ для устаревших
# клиентов: 403 «доступно только на сервере» вместо «не найдено»; скоуп
# `desktop` зарезервирован - ни одна цель в нём не выполняется и ни один
# пресет его не выдаёт. Вход OAuth переехал на `accounts` (браузер машины
# сервера + PKCE loopback), импорт кук принимает содержимое в запросе.
NATIVE = frozenset({
    "account_capture_now", "account_login_start", "account_login_stop",
    "account_visible", "browser_add_from_address", "browser_address",
    "browser_close", "browser_open", "browser_open_system_browser", "close",
    "open_file", "open_folder", "open_log", "open_path",
    "open_url", "pick_folder",
})

# Предпочтения клиента (тема, шрифт, язык): применяются локально и серверу не
# передаются - иначе клиент менял бы вид окна сервера.
LOCAL = frozenset({"theme_set", "font_set", "language_set"})

# Внутренний метод моста окна (нужен был для нативных диалогов) удалён вместе
# с окном (bind_window): пустой список держит проводку стражей как резервация.
INTERNAL = frozenset()


def scope_for(name: str) -> str | None:
    """Скоуп, который сервер требует для цели (None - цели нет по HTTP)."""
    return SCOPE_OF.get(name)


def exposed() -> frozenset:
    """Цели, доступные по HTTP (все, кроме нативных, локальных и внутренних)."""
    return frozenset(SCOPE_OF)


def is_native(name: str) -> bool:
    return name in NATIVE


def is_local(name: str) -> bool:
    return name in LOCAL


def is_internal(name: str) -> bool:
    return name in INTERNAL


def is_window_only(name: str) -> bool:
    """Цель решает только человек у сервера (§5, §7, S6): процесс сервера
    или HTTP с loopback и `server_config` (app/http/context.py)."""
    return name in WINDOW_ONLY


def window_reason(name: str) -> str:
    """Ключ подписи отказа для цели человека у сервера ("" - цель не «оконная»)."""
    return WINDOW_REASON.get(name, "")


def normalize_scopes(scopes) -> tuple:
    """Проверить список скоупов токена: чужое имя - отказ, а не «тихо отбросить».

    Молча убрать право человек не увидит: токен с мусорным скоупом выглядел бы
    как полный доступ, которого нет.
    """
    out: list[str] = []
    for scope in (scopes or ()):
        if scope not in SCOPES:
            raise ValueError(f"неизвестный скоуп: {scope}")
        if scope not in out:
            out.append(scope)
    return tuple(out)
