"""Тело сверх лимита в mesh-сервере выбрасывается кусками, а не копится.

`_read_body` обязан читать и отбрасывать остаток фиксированными кусками:
склейка всех кусков дала бы пик в 2x размера тела и удалённый DoS без
аутентификации (ревью 12.12).
"""

import io
import tracemalloc
import unittest
from unittest import mock

from app.mesh import server

LIMIT = 64 * 1024
BODY = 8 * 1024 * 1024


class _FakeHandler:
    """Только то, что читает _read_body: headers, rfile, connection, флаг."""

    _watchdog = None

    def __init__(self, body: bytes):
        self.headers = {"Content-Length": str(len(body))}
        self.rfile = io.BytesIO(body)
        self.connection = mock.Mock()
        self.close_connection = False

    def _disarm_watchdog(self) -> None:
        """Сторож запроса - часть контракта _read_body (тут его нет)."""
        self._watchdog = None


class TestOversizedBody(unittest.TestCase):
    def test_oversized_body_is_discarded_not_accumulated(self):
        body = b"x" * BODY          # до замера: сам буфер в пик не входит
        handler = _FakeHandler(body)
        tracemalloc.start()
        try:
            raw, code, reason = server._Handler._read_body(handler, LIMIT)
            _current, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        self.assertIsNone(raw)
        self.assertEqual(code, 413)
        self.assertIn("больше лимита", reason)
        self.assertLess(peak, 1024 * 1024,
                        f"тело сверх лимита копилось в памяти: пик {peak} байт")

    def test_allowed_body_is_returned_whole(self):
        body = b"y" * 1000
        handler = _FakeHandler(body)
        raw, code, _reason = server._Handler._read_body(handler, LIMIT)
        self.assertEqual((raw, code), (body, 0))


if __name__ == "__main__":
    unittest.main()
