# Flow post-production utility v2

**Goal:** turn one self-contained or two 9:16 native-audio scenes (typically 8s apiece at 720×1280 / 24fps) into an uploadable 1080×1920/30fps H.264/AAC MP4, while preserving each scene's speech, removing no content automatically, and disclosing upscale. This is a local Python 3 utility using FFmpeg/FFprobe with libx264 and libass; no external credits or model downloads. FFmpeg access is CPU-bounded (usually 1–2 threads).

## Usage

Run from the folder where `flow_post.py` is saved. Both source clips and their actual speech-to-text JSON must exist before ordinary two-scene export. Explicit single-scene mode requires only one clip and its genuine ASR file.

```bash
python flow_post.py --scene1 /path/scene1.mp4 --scene2 /path/scene2.mp4 \
  --asr1 /path/scene1-asr.json --asr2 /path/scene2-asr.json \
  --output /path/final.mp4 --preflight
```

For an intentionally complete 8–10s single scene, use the separate explicit mode (no duplicated clip, scene 2 or fabricated captions):

```bash
python flow_post.py --single-scene --scene1 /path/scene1.mp4 \
  --asr1 /path/scene1-asr.json --output /path/final.mp4 --preflight
```

Without `--single-scene`, both scenes and both ASR files are still mandatory. Supplying second-scene arguments together with `--single-scene` is rejected.

The preflight shows the actual media metadata and proposed timed captions. Review the transcription against the decoded source audio; do not assume an ASR timestamp or word is correct just because it has high confidence. If a specific ASR mistake is audible and verified, optionally supply a JSON array of one correction dictionary per scene with zero-based `segment:word` indices or whole-segment keys. For example, `[{"0:4":""}, {}]` excludes the fifth word of the first segment of scene 1 from captions (without altering speech). In explicit single-scene mode the equivalent array is `[{"0:4":""}]`. A whole segment replacement uses its existing start/end; it won't synthesize word-level timings. Never use corrections to invent dialogue. Empty captions, impossible timestamp ranges, unknown correction keys, and unusually long segment-only captions fail preflight.

After review, invoke the command again without `--preflight` and, if needed, with `--corrections /path/reviewed-corrections.json`. Output refuses to overwrite existing MP4s; successful output includes adjacent `.ass` and `.qc.json` files.

## Processing and QC

- Checks two unique square-pixel 9:16 videos (or one in explicit mode), native audio, actual speech timestamps, and 14–18 seconds overall by default or 8–10 seconds in single-scene mode. Missing scene, silent source, or major A/V duration mismatch means no export.
- Lanczos scale (not native 1080p), 30fps conversion by frame repetition/drop (not interpolated motion), scene sequence with direct cuts, no hidden crop.
- Native audio resampled/sequenced, whole-video two-pass FFmpeg loudnorm targeting -16 LUFS and -1.5 dBTP, H.264 CRF19/AAC192k in faststart MP4.
- Sparse 2–3 word captions are grouped on actual ASR times and offset by clip duration. White captions with black outline sit safely above lower app controls. No speech is generated or fabricated.
- Full final decode of audio and video, 30fps/1080×1920, codecs, A/V duration check, normalized loudness bounds, true peak, and signal presence inside each ASR speech window. This is technical QC, **not** an independent intelligibility verification. Listen to the exported video and visually review framing/caption accuracy before scheduling it.

## Verification

```bash
python -m unittest discover -s tests -v
```

Tiny one- and two-scene synthetic media exercise the production FFmpeg pipeline and validates output and speech-window signal. It does not create production content. No actual user footage or transcripts are required for the synthetic tests. Run them from the repo root with `python -m unittest discover -s tests -v`.
