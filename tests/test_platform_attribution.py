"""Площадка сайдкара не теряется: VK-файл после переиндексации - vk, не youtube."""

import tempfile
import unittest
from pathlib import Path

from app import aggregate, indexer, metadata


class TestPlatformAttribution(unittest.TestCase):
    def test_aggregate_record_keeps_platform(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "x.mp4"
            path.write_bytes(b"x")
            record = aggregate.build_record({"id": "1"}, path, platform="vk")
        self.assertEqual(record["platform"], "vk")

    def test_payload_reads_platform_from_sidecar(self):
        payload = indexer._payload({"platform": "vk", "remote_id": "-101_5",
                                    "info": {"id": "-101_5", "title": "t"}})
        self.assertEqual(payload["platform"], "vk")
        self.assertEqual(payload["info"]["platform"], "vk")

    def test_old_sidecar_keeps_youtube_default(self):
        payload = indexer._payload({"remote_id": "abc", "info": {"id": "abc"}})
        self.assertEqual(payload["platform"], "youtube")

    def test_normalize_video_uses_given_platform(self):
        data = metadata.normalize_video({"id": "5"}, platform="vk")
        self.assertEqual(data["platform"], "vk")
        self.assertEqual(data["key"], "vk:5")


if __name__ == "__main__":
    unittest.main()
