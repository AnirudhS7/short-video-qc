import json
import subprocess
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import short_video_qc as qc


class DisplayAspectTests(unittest.TestCase):
    def inspect(self, width, height, sar, rotation=0):
        video = {"codec_type": "video", "width": width, "height": height,
                 "avg_frame_rate": "30/1", "sample_aspect_ratio": sar,
                 "side_data_list": [{"rotation": rotation}]}
        metadata = {"streams": [video], "format": {"duration": "1"}}
        probe = subprocess.CompletedProcess([], 0, stdout=json.dumps(metadata))
        opts = SimpleNamespace(timeout=2, target_fps=30, fps_tolerance=.1, max_duration=30)
        with patch.object(qc.subprocess, "run", return_value=probe):
            return qc.inspect(Path(sys.executable), opts)

    def test_portrait_raster_stretched_to_landscape_fails(self):
        result = self.inspect(180, 320, "2:1")
        self.assertIn("aspect_ratio", result["failures"])

    def test_anamorphic_9_by_16_passes_geometry_check(self):
        result = self.inspect(144, 320, "5:4")
        self.assertNotIn("aspect_ratio", result["failures"])
        self.assertAlmostEqual(result["video"]["display_aspect_ratio"], 9 / 16)

    def test_quarter_turn_inverts_display_aspect(self):
        result = self.inspect(256, 180, "5:4", -90)
        self.assertNotIn("aspect_ratio", result["failures"])

    def test_unspecified_sar_preserves_square_pixel_behavior(self):
        for sar in (None, "0:1", "N/A"):
            with self.subTest(sar=sar):
                self.assertNotIn("aspect_ratio", self.inspect(180, 320, sar)["failures"])
