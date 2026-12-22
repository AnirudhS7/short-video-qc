# Short Video QC

A local, dependency-light command-line preflight for vertical short videos.
Use it after exporting from your editor to catch common delivery mistakes:
landscape framing, an unexpected frame rate, excess runtime, or a silent or
undecodable audio stream. No upload, network service, or account is needed.

## Requirements

- Python 3.9+
- FFmpeg and FFprobe installed and on your PATH

Run from the repository directory:

```sh
python -m short_video_qc export.mp4
python -m short_video_qc export.mp4 --target-fps 60 --max-duration 45
python -m short_video_qc export.mp4 --min-audio-coverage 0.90
```

The default checks are 9:16 (within 0.5%), 30 fps (within 0.1 fps),
container duration of at most 30 seconds, and first-track audio that
decodes with a peak of at least −45 dBFS. FFprobe reports average
frame rate where available. Both peak and mean levels are returned
so a quiet mix can be reviewed separately. Audio coverage is estimated from
decoded samples per channel divided by the video duration (container duration
if video duration is unavailable). Enable the optional coverage threshold to
catch significantly truncated audio tracks; the default leaves it disabled.

The command prints a JSON object to stdout. Expected outcomes:

| Code | Status | Meaning |
|---|---|---|
| 0 | pass | All configured checks passed |
| 1 | fail | One or more media checks failed; see `failures` |
| 2 | error | Invalid CLI arguments, unreadable input, missing executable, or timeout |

Invalid CLI arguments use argparse's standard stderr output rather than JSON.
For automation, save the report with `python -m short_video_qc input.mp4 > qc.json`.

## Scope

The frame-size check assumes square pixels and accounts for quarter-turn
display metadata. The frame-rate check does not prove a file has constant
frame rate. Only the first audio stream is decoded; a brief sound can meet
the peak threshold, and even a full-length track may contain silent passages. A
passing result is not proof that narration,
intelligibility, or synchronization is correct. The video stream itself is
probed, not fully decoded. This is an export check, not a platform approval
guarantee.

## Tests

```sh
python -m unittest discover -s tests -v
```

Integration tests synthesize tiny test files and require FFmpeg and FFprobe.
They cover audible, silent, missing audio, off-spec geometry/fps/runtime,
truncated and stereo audio coverage, and malformed input. No fixture downloads are needed.
