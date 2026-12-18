# format_engine

Turn a short-form video **format** plus an **input** into a finished variant.

- **Format** (`formats/*.json`) is what stays constant across posts: aspect ratio, shot pacing, transition, colour grade, label and hook typography, end card, default music.
- **Input** (`inputs/*.json`) is what changes: which clips, their order, crop focus, labels, hook line and end-card text.

Same format + new input = new variant. Point it at a folder of inputs and you get one video per input.

```bash
python format_engine.py --format formats/time-capsule.json --batch inputs/
```

```
[08:24:04] format   time-capsule: fixed = aspect, pacing, transition, type, end card
[08:24:04] batch    3 input(s) -> 3 variant(s)
[08:24:04] input    a-forward.json  hook="Same ornament. 61 years."  order=forward
[08:24:04] plan     8 shots -> 1080x1920 @ 24fps, dissolve 0.4s, length 20.5s
[08:24:31] done     time-capsule__a-forward.mp4  (25.1 MB, 26.1s)
...
[08:25:09] summary  3 variants ready in out/
```

Full log: [run.log](run.log)

## How it works

For each input the engine builds one ffmpeg filter graph:

1. trims each clip and reframes 16:9 to 9:16 around a per-shot `focus` point
2. applies the format's grade and draws the shot label
3. chains shots with the format's transition at computed offsets
4. appends the format's end card, with the input's text fading in line by line
5. overlays the input's hook, auto-wrapped to the format's safe width, for the first seconds
6. trims and fades the music to the exact runtime and encodes H.264/AAC

## Example: "time-capsule"

One object stays fixed while the decades change around it. The clips come from my short film *The Ornament* (generated with Seedance 2.5). The three inputs show how one format yields different posts:

| input | change |
|---|---|
| `a-forward` | all eras in order, hook "Same ornament. 61 years." |
| `b-rewind` | same clips reversed, new hook and end card |
| `c-pov` | four shots only, POV hook, one-line end card |

**Demo video (45 s):** [format-engine-demo.mp4](format-engine-demo.mp4), the run above plus the three variants side by side.

Requirements: Python 3.9+, ffmpeg. Font paths in `formats/time-capsule.json` point to standard Linux font locations; change them to any .ttf on your machine.

The source clips are not included in this repo. Put your own clips in `clips/` and reference them by file name in an input.
