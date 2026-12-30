#!/usr/bin/env python3
# 音频质检脚本模板（G-AUDIO-QA · 需要 PATH 里有 ffmpeg，或用环境变量 FFMPEG 指定路径）
# 复制为 tools/audio_qa.py → 只改顶部 CONFIG → python3 tools/audio_qa.py
#
# 它做什么：扫描音频目录 → 用 ffmpeg 量测 → 写 tools/audio_qa.json 清单（governance-gates 的 G-AUDIO-QA 读它）→ 校验区间
#   BGM：综合响度（ebur128 LUFS）+ 真峰值 + 首/尾静音（silencedetect）+ 循环接缝跳变（首尾 PCM 相邻差）
#   SFX：真峰值（dBFS）+ 非静音
# 退出码：0 通过 · 1 有不合格项 · 2 缺 ffmpeg 或目录不存在
import json
import os
import re
import shutil
import subprocess
import sys
from array import array

CONFIG = {
    "audio_dir": "public/assets/audio",  # 运行时音频目录（.mp3/.wav；按项目改）
    "manifest": "tools/audio_qa.json",  # 输出/校验的质检清单（相对脚本根目录）
    "bgm_prefix": "bgm_",  # 文件名以它开头 → BGM；其余按 SFX
    "exclude": [],  # 不参与质检的文件名前缀（如 ['ui_']）
    "lufs_range": (-19.0, -17.0),  # BGM 综合响度区间（默认 -18 ±1 LUFS）
    "sfx_peak_range": (-4.0, -2.0),  # SFX 峰值区间（默认 -3 dBFS ±1；按项目可调）
    "min_bytes": 1024,
    "max_head_silence_ms": 50,  # BGM 开头静音上限（循环不得有空拍）
    "max_tail_silence_ms": 80,  # BGM 结尾静音上限
    "min_bgm_seconds": 8.0,  # BGM 最短时长（防残片）
    "seam_window": 400,  # 循环接缝检查：首/尾各取多少采样
    "silence_db": -45,  # silencedetect 阈值（dB）
}

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FF = os.environ.get("FFMPEG") or shutil.which("ffmpeg")


def resolve(p):
    return p if os.path.isabs(p) else os.path.join(ROOT, p)


def run(cmd, binary=False):
    p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if binary:
        return p.stdout
    return p.stderr.decode("utf-8", "replace")


def parse_duration(stderr):
    m = re.search(r"Duration:\s*(\d+):(\d+):([\d.]+)", stderr or "")
    if not m:
        return None
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))


def measure(file_path):
    """返回 {seconds, lufs, peak_db, head_ms, tail_ms, loop_ok}（不可得项为 None）"""
    out = run([FF, "-hide_banner", "-nostats", "-i", file_path, "-af", "ebur128=peak=true", "-f", "null", "-"])
    seconds = parse_duration(out)
    lufs_m = re.findall(r"I:\s+(-?[\d.]+)\s+LUFS", out)
    peak_m = re.findall(r"Peak:\s+(-?[\d.]+)\s+dBFS", out)
    lufs = float(lufs_m[-1]) if lufs_m else None
    peak = float(peak_m[-1]) if peak_m else None
    return {"seconds": seconds, "lufs": lufs, "peak_db": peak}


def edge_silence(file_path, seconds):
    """用 silencedetect 求首/尾静音毫秒数"""
    out = run([
        FF, "-hide_banner", "-nostats", "-i", file_path,
        "-af", f"silencedetect=noise={CONFIG['silence_db']}dB:d=0.05", "-f", "null", "-",
    ])
    starts = [float(x) for x in re.findall(r"silence_start:\s*(-?[\d.]+)", out)]
    ends = [float(x) for x in re.findall(r"silence_end:\s*([\d.]+)", out)]
    if not starts or not ends or seconds is None:
        return 0.0, 0.0
    head = 0.0
    tail = 0.0
    for i, s in enumerate(starts):
        if s <= 0.02 and i < len(ends):
            head = max(0.0, ends[i] - max(0.0, s))
    # 尾静音：最后一段 silence 的起点到结尾
    for i, s in enumerate(starts):
        e = ends[i] if i < len(ends) else seconds
        if e >= seconds - 0.12 and s > 0.05:
            tail = max(0.0, seconds - max(0.0, s))
    return head * 1000.0, tail * 1000.0


def seam_ok(file_path):
    """循环接缝：解码短窗 PCM，比较「末采样→首采样」跳变 vs 首/尾局部相邻差分位"""
    raw = run([FF, "-v", "error", "-i", file_path, "-f", "s16le", "-ac", "1", "-ar", "8000", "-"], binary=True)
    if not raw or len(raw) < 4:
        return None
    samples = array("h")
    samples.frombytes(raw[: (len(raw) // 2) * 2])
    if sys.byteorder != "little":
        samples.byteswap()
    n = CONFIG["seam_window"]
    if len(samples) < 2 * n + 2:
        return None
    first = samples[:n]
    last = samples[-n:]
    diffs = [abs(first[i + 1] - first[i]) for i in range(n - 1)] + [abs(last[i + 1] - last[i]) for i in range(n - 1)]
    diffs.sort()
    p999 = diffs[int(0.999 * (len(diffs) - 1))]
    seam = abs(int(samples[0]) - int(samples[-1]))
    return seam <= max(p999, 64)


def main():
    if not FF:
        print("✗ 未找到 ffmpeg：安装 ffmpeg，或设置环境变量 FFMPEG=/path/to/ffmpeg 后重跑", file=sys.stderr)
        return 2
    adir = resolve(CONFIG["audio_dir"])
    if not os.path.isdir(adir):
        print(f"✗ 音频目录不存在：{adir}", file=sys.stderr)
        return 2
    files = sorted(
        f for f in os.listdir(adir)
        if f.lower().endswith((".mp3", ".wav", ".ogg", ".m4a"))
        and not any(f.startswith(x) for x in CONFIG["exclude"])
    )
    entries, problems = [], []
    for f in files:
        fp = os.path.join(adir, f)
        name = os.path.splitext(f)[0]
        kind = "bgm" if name.startswith(CONFIG["bgm_prefix"]) else "sfx"
        size = os.path.getsize(fp)
        m = measure(fp)
        ent = {"name": name, "kind": kind, "file": f, "seconds": m["seconds"], "peak_db": m["peak_db"]}
        if size < CONFIG["min_bytes"]:
            problems.append(f"{f}: 体积 {size}B 过小（疑似静音/空文件）")
        if kind == "bgm":
            ent["lufs"] = m["lufs"]
            head_ms, tail_ms = edge_silence(fp, m["seconds"])
            ent["head_silence_ms"] = round(head_ms, 1)
            ent["tail_silence_ms"] = round(tail_ms, 1)
            seam = seam_ok(fp)
            loop_ok = seam is not False and head_ms <= CONFIG["max_head_silence_ms"] and tail_ms <= CONFIG["max_tail_silence_ms"]
            ent["loop_ok"] = bool(loop_ok)
            lo, hi = CONFIG["lufs_range"]
            if m["lufs"] is None or not (lo <= m["lufs"] <= hi):
                problems.append(f"{f}: BGM 综合响度 {m['lufs']} LUFS 不在 [{lo}, {hi}]（两遍 loudnorm 到目标值）")
            if m["seconds"] is None or m["seconds"] < CONFIG["min_bgm_seconds"]:
                problems.append(f"{f}: BGM 时长 {m['seconds']}s 过短（< {CONFIG['min_bgm_seconds']}s）")
            if head_ms > CONFIG["max_head_silence_ms"]:
                problems.append(f"{f}: BGM 开头静音 {head_ms:.0f}ms（> {CONFIG['max_head_silence_ms']}ms，循环会空拍）")
            if tail_ms > CONFIG["max_tail_silence_ms"]:
                problems.append(f"{f}: BGM 结尾静音 {tail_ms:.0f}ms（> {CONFIG['max_tail_silence_ms']}ms，循环会空拍）")
            if seam is False:
                problems.append(f"{f}: BGM 循环接缝跳变过大（首尾采样差超过局部相邻差分位，切环会爆音）")
        else:
            lo, hi = CONFIG["sfx_peak_range"]
            if m["peak_db"] is None or not (lo <= m["peak_db"] <= hi):
                problems.append(f"{f}: SFX 峰值 {m['peak_db']} dBFS 不在 [{lo}, {hi}]（统一峰值，混音层级由调用处 dB 决定）")
            if m["peak_db"] is not None and m["peak_db"] < -40:
                problems.append(f"{f}: SFX 近乎静音（峰值 {m['peak_db']} dBFS，检查裁剪源片段）")
        entries.append(ent)

    mpath = resolve(CONFIG["manifest"])
    os.makedirs(os.path.dirname(mpath), exist_ok=True)
    with open(mpath, "w", encoding="utf-8") as fh:
        json.dump(entries, fh, ensure_ascii=False, indent=1)

    print(f"\n== 音频质检（{len(entries)} 条 → {CONFIG['manifest']}）==")
    for e in entries:
        if e["kind"] == "bgm":
            print(f"  {e['file']:<28} BGM  LUFS {e['lufs']}  peak {e['peak_db']}dB  头静音 {e.get('head_silence_ms')}ms  尾静音 {e.get('tail_silence_ms')}ms  loop_ok={e['loop_ok']}")
        else:
            print(f"  {e['file']:<28} SFX  peak {e['peak_db']}dB  {e['seconds']}s")
    if problems:
        print(f"\n✗ 不合格 {len(problems)} 项：")
        for p in problems:
            print(f"    - {p}")
        return 1
    print(f"\n✓ 全部通过（BGM 响度 {CONFIG['lufs_range']} LUFS / SFX 峰值 {CONFIG['sfx_peak_range']} dBFS / 循环与静音达标）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
