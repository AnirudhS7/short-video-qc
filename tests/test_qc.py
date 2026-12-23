import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import short_video_qc as qc


class UnitTests(unittest.TestCase):
    def test_framerate(self):
        self.assertAlmostEqual(qc.fps("30000/1001"), 29.97003, places=4)
        for value in ("0/0", "N/A", None, "-30/1"):
            self.assertIsNone(qc.fps(value))

    def test_meter(self):
        self.assertEqual(qc.meter("a mean_volume: -21.1 dB\na max_volume: -9.0 dB"), (-21.1, -9.0))
        self.assertEqual(qc.meter("no samples"), (None, None))


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg tools unavailable")
class CliTests(unittest.TestCase):
    def fixture(self, root, name, video="160x284", rate=30, audio=None):
        path = Path(root, name + ".mkv")
        cmd = ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"color=s={video}:r={rate}:d=1"]
        if audio:
            cmd += ["-f", "lavfi", "-i", audio, "-c:a", "pcm_s16le"]
        subprocess.run(cmd + ["-t", "1", "-c:v", "ffv1", str(path)], check=True)
        return path

    def cli(self, path, *args):
        r = subprocess.run([sys.executable, "-m", "short_video_qc", str(path), *args],
                           capture_output=True, text=True, check=False)
        return r.returncode, json.loads(r.stdout)

    def test_clean(self):
        with tempfile.TemporaryDirectory() as tmp:
            video = self.fixture(tmp, "tone", audio="sine=frequency=440:sample_rate=48000")
            code, report = self.cli(video)
            self.assertEqual(code, 0, report)
            self.assertEqual(report["video"]["fps"], 30)
            self.assertGreater(report["audio"]["peak_dbfs"], -25)

    def test_silence_and_no_audio(self):
        with tempfile.TemporaryDirectory() as tmp:
            silent = self.fixture(tmp, "silent", audio="anullsrc=r=48000:cl=mono")
            noaudio = self.fixture(tmp, "noaudio")
            self.assertEqual(self.cli(silent)[1]["failures"], ["audio_below_peak_threshold"])
            self.assertEqual(self.cli(noaudio)[1]["failures"], ["missing_audio"])
            self.assertEqual(self.cli(silent)[0], 1)

    def test_rejects_long_silent_gap(self):
        with tempfile.TemporaryDirectory() as tmp:
            delayed = self.fixture(tmp, "delay", audio="aevalsrc=if(lt(t\\,0.4)\\,0\\,0.2*sin(2*PI*440*t)):s=48000")
            full = self.fixture(tmp, "full", audio="sine=frequency=440:sample_rate=48000")
            self.assertEqual(self.cli(delayed)[0], 0)
            code, report = self.cli(delayed, "--max-silent-gap", "0.25")
            self.assertEqual(code, 1, report)
            self.assertIn("audio_silent_gap", report["failures"])
            self.assertAlmostEqual(report["audio"]["longest_silent_gap_seconds"], 0.4, places=2)
            code, report = self.cli(full, "--max-silent-gap", "0.25")
            self.assertEqual(code, 0, report)
            self.assertEqual(report["audio"]["longest_silent_gap_seconds"], 0)

    def test_rejects_trailing_silence(self):
        with tempfile.TemporaryDirectory() as tmp:
            trailing = self.fixture(tmp, "trail", audio="aevalsrc=if(lt(t\\,0.6)\\,0.2*sin(2*PI*440*t)\\,0):s=48000")
            code, report = self.cli(trailing, "--max-silent-gap", "0.25")
            self.assertEqual(code, 1, report)
            self.assertIn("audio_silent_gap", report["failures"])
            self.assertAlmostEqual(report["audio"]["longest_silent_gap_seconds"], 0.4, places=2)

    def test_wrong_format(self):
        with tempfile.TemporaryDirectory() as tmp:
            landscape = self.fixture(tmp, "landscape", video="284x160", rate=24, audio="sine=frequency=440")
            code, report = self.cli(landscape, "--max-duration", "0.8")
            self.assertEqual(code, 1)
            self.assertEqual(set(report["failures"]), {"aspect_ratio", "frame_rate", "duration"})

    def test_invalid(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp, "bad.mp4")
            bad.write_text("not a video")
            self.assertEqual(self.cli(bad)[0], 2)
            self.assertEqual(self.cli(bad)[1]["status"], "error")
