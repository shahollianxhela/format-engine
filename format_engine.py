#!/usr/bin/env python3
"""
format_engine — turn a content FORMAT + an INPUT into a finished short-form video.

A format is what stays the same across posts (aspect, pacing, transitions,
type style, hook placement, end card). An input is what changes (clips,
labels, hook line, order, music). Same format + new input = new variant.

Usage:
  python format_engine.py --format formats/time-capsule.json --input inputs/a-forward.json
  python format_engine.py --format formats/time-capsule.json --batch inputs/   # every input -> one variant
"""
import argparse, json, subprocess, sys, time, shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def log(step, msg):
    print(f"[{time.strftime('%H:%M:%S')}] {step:<8} {msg}", flush=True)


def probe_duration(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=nw=1:nk=1", str(path)],
        capture_output=True, text=True, check=True)
    return float(out.stdout.strip())


def esc(text):
    # escape for ffmpeg drawtext
    return (text.replace("\\", "\\\\").replace(":", "\\:")
                .replace("'", "\u2019").replace("%", "\\%"))


def shot_filter(i, shot, fmt):
    """Per-shot chain: trim -> reframe to target aspect -> grade -> label."""
    W, H = fmt["width"], fmt["height"]
    t0, t1 = shot.get("in", 0), shot["out"]
    focus = shot.get("focus", 0.5)          # 0 = left edge, 1 = right edge
    crop_w = f"ih*{W}/{H}"
    crop_x = f"(iw-{crop_w})*{focus}"
    lab = fmt["label"]
    chain = [
        f"[{i}:v]trim={t0}:{t1},setpts=PTS-STARTPTS",
        f"crop={crop_w}:ih:{crop_x}:0",
        f"scale={W}:{H}:flags=lanczos,setsar=1,fps={fmt['fps']}",
        fmt.get("grade", "null"),
    ]
    if shot.get("label"):
        chain.append(
            f"drawtext=fontfile='{lab['font']}':text='{esc(shot['label'])}':"
            f"fontsize={lab['size']}:fontcolor={lab['color']}:"
            f"x={lab['x']}:y={lab['y']}:shadowcolor=black@0.5:shadowx=2:shadowy=2")
    return ",".join(chain) + f"[s{i}]"


def build(fmt, inp, out_path):
    W, H, fps = fmt["width"], fmt["height"], fmt["fps"]
    xf = fmt["transition"]["duration"]
    shots = inp["shots"]
    if inp.get("order") == "reverse":
        shots = list(reversed(shots))

    clip_dir = ROOT / inp.get("clip_dir", "clips")
    args, filters = ["ffmpeg", "-y", "-v", "error", "-stats"], []
    lengths = []
    for i, s in enumerate(shots):
        src = clip_dir / s["clip"]
        if "out" not in s:
            s["out"] = min(probe_duration(src), s.get("in", 0) + fmt["shot_max"])
        lengths.append(s["out"] - s.get("in", 0))
        args += ["-i", str(src)]
        filters.append(shot_filter(i, s, fmt))

    # chain shots with the format's transition
    prev, offset = "s0", lengths[0] - xf
    for i in range(1, len(shots)):
        nxt = f"x{i}"
        filters.append(f"[{prev}][s{i}]xfade=transition={fmt['transition']['type']}:"
                       f"duration={xf}:offset={offset:.3f}[{nxt}]")
        prev, offset = nxt, offset + lengths[i] - xf
    body_len = offset + xf

    # end card (format-owned) + hook (input-owned)
    end = fmt["end_card"]
    hook, h = inp.get("hook", ""), fmt["hook"]
    end_lines = inp.get("end_card", end["default"])
    filters.append(f"color=c={end['bg']}:s={W}x{H}:r={fps}:d={end['duration']}[ec0]")
    ec = "[ec0]"
    for j, line in enumerate(end_lines):
        y = f"(h/2)-{end['size']}+{j * int(end['size'] * 1.6)}"
        size = end["size"] if j == 0 else int(end["size"] * 0.6)
        filters.append(f"{ec}drawtext=fontfile='{end['font']}':text='{esc(line)}':"
                       f"fontsize={size}:fontcolor={end['color']}:x=(w-tw)/2:y={y}:"
                       f"alpha='min(1,max(0,(t-{0.3 + j * 0.6})/0.6))'[ec{j + 1}]")
        ec = f"[ec{j + 1}]"
    filters.append(f"[{prev}]{ec}xfade=transition=fadeblack:duration={xf}:"
                   f"offset={body_len - xf:.3f}[cut]")
    total = body_len - xf + end["duration"]

    if hook:
        # wrap the hook so any input line fits the format's safe width
        max_chars = int(W * 0.82 / (h["size"] * 0.6))
        lines, cur = [], ""
        for word in hook.split():
            if cur and len(cur) + 1 + len(word) > max_chars:
                lines.append(cur); cur = word
            else:
                cur = f"{cur} {word}".strip()
        lines.append(cur)
        src = "[cut]"
        for j, line in enumerate(lines):
            tag = "[v]" if j == len(lines) - 1 else f"[hk{j}]"
            y = h["y"] + j * int(h["size"] * 1.25 + h["pad"])
            filters.append(
                f"{src}drawtext=fontfile='{h['font']}':text='{esc(line)}':fontsize={h['size']}:"
                f"fontcolor={h['color']}:x=(w-tw)/2:y={y}:box=1:boxcolor={h['box']}:"
                f"boxborderw={h['pad']}:enable='lt(t,{h['hold']})'{tag}")
            src = tag
    else:
        filters.append("[cut]null[v]")

    music = ROOT / inp.get("music", fmt["music"])
    args += ["-i", str(music)]
    a = len(shots)
    filters.append(f"[{a}:a]atrim=0:{total:.3f},afade=t=in:d=0.4,"
                   f"afade=t=out:st={total - 1.5:.3f}:d=1.5[a]")

    args += ["-filter_complex", ";".join(filters), "-map", "[v]", "-map", "[a]",
             "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
             "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(out_path)]
    return args, len(shots), total


def run_one(fmt, inp_path, out_dir):
    inp = json.loads(Path(inp_path).read_text())
    name = inp.get("name", Path(inp_path).stem)
    out = out_dir / f"{fmt['name']}__{name}.mp4"
    log("input", f"{Path(inp_path).name}  hook=\"{inp.get('hook', '')}\"  order={inp.get('order', 'forward')}")
    args, n, total = build(fmt, inp, out)
    log("plan", f"{n} shots -> {fmt['width']}x{fmt['height']} @ {fmt['fps']}fps, "
                f"{fmt['transition']['type']} {fmt['transition']['duration']}s, length {total:.1f}s")
    t = time.time()
    log("render", "ffmpeg filter graph built, encoding...")
    subprocess.run(args, check=True, stderr=subprocess.DEVNULL)
    log("done", f"{out.name}  ({out.stat().st_size / 1e6:.1f} MB, {time.time() - t:.1f}s)")
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--format", required=True)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--input")
    g.add_argument("--batch", help="folder of input JSON files")
    ap.add_argument("--out", default="out")
    a = ap.parse_args()

    if not shutil.which("ffmpeg"):
        sys.exit("ffmpeg not found")
    fmt = json.loads(Path(a.format).read_text())
    out_dir = ROOT / a.out
    out_dir.mkdir(exist_ok=True)
    log("format", f"{fmt['name']}: fixed = aspect, pacing, transition, type, end card")

    inputs = sorted(Path(a.batch).glob("*.json")) if a.batch else [Path(a.input)]
    log("batch", f"{len(inputs)} input(s) -> {len(inputs)} variant(s)")
    made = [run_one(fmt, p, out_dir) for p in inputs]
    log("summary", f"{len(made)} variants ready in {a.out}/")


if __name__ == "__main__":
    main()
