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
```

The default checks are 9:16 (within 0.5%), 30 fps (within 0.1 fps),
container duration of at most 30 seconds, and first-track audio that
decodes with a peak of at least −45 dBFS. FFprobe reports average
frame rate where available. Both peak and mean levels are returned
so a quiet mix can be reviewed separately.

The command prints a JSON object to stdout. Expected outcomes:

| Code | Status | Meaning |
|---|---|---|
| 0 | pass | All configured checks passed |
| 1 | fail | One or more media checks failed; see `failures` |
| 2 | error | Invalid CLI arguments, unreadable input, missing executable, or timeout |

Invalid CLI arguments use argparse's standard stderr output rather than JSON.
For automation, save the report with `python -m short_video_qc input.mp4 > qc.json`.

## Scope

The 9:16 check uses sample aspect ratio (pixel shape) and quarter-turn
display rotation. When pixel shape is unspecified, it assumes square pixels.
The JSON field `display_aspect_ratio` is the resulting width-to-height ratio;
`display_width` and `display_height` are the rotated raster dimensions. The frame-rate check does not prove a file has constant
frame rate. Only the first audio stream is decoded; a brief sound can meet
the peak threshold, so a passing result is not proof that narration,
intelligibility, or synchronization is correct. The video stream itself is
probed, not fully decoded. This is an export check, not a platform approval
guarantee.

## Tests

```sh
python -m unittest discover -s tests -v
```

Integration tests synthesize tiny test files and require FFmpeg and FFprobe.
They cover audible, silent, missing audio, off-spec geometry/fps/runtime,
and malformed input. No fixture downloads are needed.
