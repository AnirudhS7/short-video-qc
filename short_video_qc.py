"""Check local vertical video files for mechanical publishing requirements."""
import argparse
from fractions import Fraction
import json
import math
from pathlib import Path
import re
import subprocess


def fps(value):
    """Convert a positive FFprobe rational frame rate to a finite float."""
    try:
        result = float(Fraction(value))
        return result if math.isfinite(result) and result > 0 else None
    except (TypeError, ValueError, ZeroDivisionError, OverflowError):
        return None


def meter(stderr):
    """Read FFmpeg volumedetect mean and peak (dBFS)."""
    def get(name):
        result = re.search(rf"\b{name}_volume:\s*(-?\d+(?:\.\d+)?)\s*dB", stderr)
        return float(result[1]) if result else None
    return get("mean"), get("max")


def finite(value):
    try:
        number = float(value)
        if math.isfinite(number):
            return number
    except (ValueError, TypeError):
        pass
    return None


def inspect(input_path, opts):
    path = Path(input_path).resolve()
    if not path.is_file():
        raise ValueError("Input must be an existing local file.")
    p = subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)],
        capture_output=True, text=True, errors="replace", timeout=opts.timeout, check=True)
    meta = json.loads(p.stdout)
    streams = meta.get("streams", [])
    video = next((s for s in streams if s["codec_type"] == "video"
                  and not s.get("disposition", {}).get("attached_pic")), {})
    audio = next((s for s in streams if s["codec_type"] == "audio"), {})
    w, h = video.get("width"), video.get("height")
    rate = fps(video.get("avg_frame_rate")) or fps(video.get("r_frame_rate"))
    rotation = next((finite(d["rotation"]) for d in video.get("side_data_list", [])
                     if "rotation" in d), 0)
    rotated = rotation is not None and int(round(rotation)) % 180 == 90
    dw, dh = (h, w) if rotated else (w, h)
    duration = finite(meta.get("format", {}).get("duration"))
    failures = []
    if not video:
        failures.append("missing_video")
    else:
        if not dw or not dh or abs((dw / dh) / (9 / 16) - 1) > .005:
            failures.append("aspect_ratio")
        if rate is None or abs(rate - opts.target_fps) > opts.fps_tolerance:
            failures.append("frame_rate")
    if duration is None or not 0 < duration <= opts.max_duration:
        failures.append("duration")
    mean = peak = longest_silence = None
    if not audio:
        failures.append("missing_audio")
    else:
        audio_filter = "volumedetect"
        if opts.max_silent_gap:
            audio_filter = f"silencedetect=n={opts.min_audio_peak}dB:d=0.05,volumedetect"
        p = subprocess.run(
            ["ffmpeg", "-hide_banner", "-nostdin", "-nostats", "-v", "info", "-xerror",
             "-i", str(path), "-map", "0:a:0", "-af", audio_filter, "-f", "null", "-"],
            capture_output=True, text=True, errors="replace", timeout=opts.timeout, check=False)
        mean, peak = meter(p.stderr)
        if p.returncode or peak is None or not re.search(r"\bn_samples:\s*[1-9]\d*\b", p.stderr):
            failures.append("audio_decode")
        else:
            if peak < opts.min_audio_peak:
                failures.append("audio_below_peak_threshold")
            if opts.max_silent_gap:
                silences = [float(value) for value in re.findall(r"\bsilence_duration:\s*([0-9]+(?:\.[0-9]+)?)\b", p.stderr)]
                longest_silence = max(silences, default=0.0)
                if longest_silence > opts.max_silent_gap + 0.001:
                    failures.append("audio_silent_gap")
    return {
        "status": "fail" if failures else "pass",
        "failures": failures,
        "duration_seconds": duration,
        "video": {"width": w, "height": h, "display_width": dw, "display_height": dh,
                  "rotation_degrees": rotation, "fps": rate},
        "audio": {"present": bool(audio), "mean_dbfs": mean, "peak_dbfs": peak,
                  "longest_silent_gap_seconds": longest_silence},
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file")
    parser.add_argument("--target-fps", type=float, default=30)
    parser.add_argument("--fps-tolerance", type=float, default=.1)
    parser.add_argument("--max-duration", type=float, default=30)
    parser.add_argument("--min-audio-peak", type=float, default=-45)
    parser.add_argument("--max-silent-gap", type=float, default=0,
                        help="maximum detected silent gap in seconds (0 disables; minimum 0.05)")
    parser.add_argument("--timeout", type=float, default=60, help="seconds per subprocess")
    opts = parser.parse_args(argv)
    values = (opts.target_fps, opts.fps_tolerance, opts.max_duration, opts.min_audio_peak, opts.timeout, opts.max_silent_gap)
    if (not all(map(math.isfinite, values)) or min(opts.target_fps, opts.max_duration, opts.timeout) <= 0
            or opts.fps_tolerance < 0 or not -90 < opts.min_audio_peak <= 0
            or (opts.max_silent_gap != 0 and opts.max_silent_gap < .05)):
        parser.error("Use positive fps/duration/timeout, nonnegative tolerance, audio peak in (-90, 0], and silent gap 0 or at least 0.05 seconds.")
    try:
        result = inspect(opts.file, opts)
        code = int(bool(result["failures"]))
    except FileNotFoundError as e:
        result, code = {"status": "error", "error": f"Required executable unavailable: {e.filename}"}, 2
    except subprocess.CalledProcessError:
        result, code = {"status": "error", "error": "FFprobe could not read this media file."}, 2
    except subprocess.TimeoutExpired:
        result, code = {"status": "error", "error": "Media inspection timed out."}, 2
    except (ValueError, OSError) as e:
        result, code = {"status": "error", "error": str(e)}, 2
    print(json.dumps(result, indent=2, allow_nan=False))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
