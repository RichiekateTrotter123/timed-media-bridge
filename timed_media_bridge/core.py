"""Offline video preparation, integrity verification and bounded batch delivery."""
from __future__ import annotations

import hashlib
import json
import math
import re
from fractions import Fraction
from pathlib import Path
import shutil
import subprocess
import tempfile
import wave

SCHEMA_VERSION = 1

class BridgeError(RuntimeError):
    """Invalid or unsupported media, bundle, or batch."""

def sha256(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()

def run(args: list[str], *, stderr: bool = False) -> str:
    try:
        p = subprocess.run(args, check=True, stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, text=True)
    except FileNotFoundError as e:
        raise BridgeError("Install FFmpeg and ffprobe and add them to PATH.") from e
    except subprocess.CalledProcessError as e:
        raise BridgeError(f"{args[0]} failed: {e.stderr[-1500:]}") from e
    return p.stderr if stderr else p.stdout

def probe(source: Path) -> dict:
    # Input is an existing local file; no URLs accepted.
    if not source.is_file():
        raise BridgeError("Input must be an existing local file.")
    # Explicitly limit FFmpeg's input protocol; playlists may not fetch remote media.
    raw = json.loads(run(["ffprobe", "-v", "error", "-protocol_whitelist", "file",
                          "-format_whitelist", "mov,matroska,webm,avi,mpegts,mpeg",
                          "-show_streams", "-show_format", "-of", "json", str(source)]))
    streams = raw.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"
                  and not s.get("disposition", {}).get("attached_pic")), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if not video or not audio:
        raise BridgeError("This release requires a video stream and an audio stream.")
    d = raw.get("format", {}).get("duration")
    try:
        duration = float(d)
    except (ValueError, TypeError) as e:
        raise BridgeError("Could not establish a finite media duration.") from e
    if not math.isfinite(duration) or duration <= 0:
        raise BridgeError("Input duration must be positive and finite.")
    return {"duration": duration, "video": video, "audio": audio}

def asset(path: Path, root: Path) -> dict:
    return {"path": path.relative_to(root).as_posix(), "bytes": path.stat().st_size,
            "sha256": sha256(path)}

def safe_asset(root: Path, entry: dict) -> Path:
    try:
        rel = Path(entry["path"])
        if rel.is_absolute() or ".." in rel.parts:
            raise BridgeError("Unsafe path in manifest.")
        p = (root / rel).resolve(strict=True)
        if not p.is_relative_to(root.resolve()) or not p.is_file():
            raise BridgeError("Asset is outside bundle or is not a regular file.")
    except (KeyError, OSError, TypeError, ValueError) as e:
        raise BridgeError("Invalid asset path in manifest.") from e
    if p.stat().st_size != entry.get("bytes") or sha256(p) != entry.get("sha256"):
        raise BridgeError("Asset integrity check failed.")
    return p

def prepare(source: Path, output: Path, *, window_seconds: int = 10,
            frame_step: int = 2, width: int = 640, sample_rate: int = 24000,
            channels: int = 1, jpeg_quality: int = 4) -> dict:
    """Prepare a fresh immutable bundle; never overwrite an existing destination."""
    source = source.expanduser().resolve()
    output = output.expanduser().resolve()
    if not (1 <= window_seconds <= 600 and 1 <= frame_step <= window_seconds
            and window_seconds % frame_step == 0):
        raise BridgeError("Use positive whole seconds; frame step must divide window length.")
    if not (64 <= width <= 4096 and width % 2 == 0 and 8000 <= sample_rate <= 96000
            and channels in (1, 2) and 2 <= jpeg_quality <= 12):
        raise BridgeError("Invalid width, sample rate, channel count or JPEG quality.")
    if output.exists():
        raise BridgeError("Output already exists; choose a fresh directory.")
    meta = probe(source)
    total_samples = round(meta["duration"] * sample_rate)
    if total_samples < 1:
        raise BridgeError("Input is shorter than one output audio sample.")
    duration = total_samples / sample_rate
    output.parent.mkdir(parents=True, exist_ok=True)
    root = Path(tempfile.mkdtemp(prefix=".bridge-build-", dir=output.parent))
    try:
        (root / "audio").mkdir()
        (root / "frames").mkdir()
        pcm = root / "_decoded.pcm"
        base = ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error",
                "-protocol_whitelist", "file", "-format_whitelist",
                "mov,matroska,webm,avi,mpegts,mpeg", "-i", str(source)]
        # FFmpeg normalizes the source timeline to the container start. The
        # resampler preserves relative audio timing and fills timestamp gaps.
        run(base + ["-map", f"0:{meta['audio']['index']}", "-vn", "-af",
                    f"aresample={sample_rate}:async=1:first_pts=0",
                    "-ac", str(channels), "-ar", str(sample_rate),
                    "-c:a", "pcm_s16le", "-f", "s16le", str(pcm)])
        # Select the first decoded frame in each non-empty sampling cell.
        # Unlike the fps filter, select doesn't synthesize repeated frames.
        video_cmd = base.copy()
        video_cmd[video_cmd.index("error")] = "info"
        selector = f"gte(t,0)*(isnan(prev_selected_t)+gt(floor(t/{frame_step}),floor(prev_selected_t/{frame_step})))"
        log = run(video_cmd + ["-map", f"0:{meta['video']['index']}", "-an", "-vf",
                    f"select='{selector}',scale='min({width},iw)':-2:flags=lanczos,showinfo",
                    "-fps_mode", "passthrough", "-q:v", str(jpeg_quality), "-threads", "1",
                    "-start_number", "0", str(root / "frames" / "%08d.jpg")], stderr=True)
        frames = sorted((root / "frames").glob("*.jpg"))
        bases = re.findall(r"config in time_base:\s*(\d+/\d+)", log)
        pts = re.findall(r"\bn:\s*\d+\s+pts:\s*(-?\d+)\s+pts_time:", log)
        if not frames or len(frames) != len(pts) or not bases:
            raise BridgeError("Decoded frame timestamps could not be matched to output images.")
        time_base = Fraction(bases[0])
        frame_entries = []
        for p, stamp in zip(frames, pts):
            t = float(int(stamp) * time_base)
            if not 0 <= t < duration:
                p.unlink()
                continue
            frame_entries.append({"time_seconds": t, "pts": int(stamp),
                                  "time_base": str(time_base), **asset(p, root)})
        if not frame_entries:
            raise BridgeError("No frames fall within the media duration.")
        decoded_samples = pcm.stat().st_size // (2 * channels)
        windows = []
        window_samples = window_seconds * sample_rate
        frames_by_window = {}
        for f in frame_entries:
            frames_by_window.setdefault(f["time_seconds"] // window_seconds, []).append(f)
        with pcm.open("rb") as decoded:
            for index, start in enumerate(range(0, total_samples, window_samples)):
                end = min(start + window_samples, total_samples)
                n = end - start
                data = decoded.read(n * channels * 2)
                padding = n * channels * 2 - len(data)
                if padding:
                    data += bytes(padding)
                path = root / "audio" / f"{index:08d}.wav"
                with wave.open(str(path), "wb") as w:
                    w.setnchannels(channels)
                    w.setsampwidth(2)
                    w.setframerate(sample_rate)
                    w.writeframes(data)
                windows.append({"index": index, "start_seconds": start / sample_rate,
                                "end_seconds": end / sample_rate, "audio_samples": n,
                                "end_padding_samples": padding // (2 * channels),
                                "audio": asset(path, root),
                                "frames": frames_by_window.get(index, [])})
        pcm.unlink()
        manifest = {"schema": SCHEMA_VERSION, "source_sha256": sha256(source),
                    "source_bytes": source.stat().st_size, "duration_seconds": duration,
                    "window_seconds": window_seconds, "frame_step_seconds": frame_step,
                    "frame_width_limit": width, "jpeg_quality": jpeg_quality,
                    "sample_rate": sample_rate, "channels": channels,
                    "audio_encoding": "PCM signed 16-bit little-endian WAV",
                    "decoded_audio_samples": decoded_samples,
                    "frame_timestamp_kind": "decoded frame PTS relative to normalized media timeline",
                    "windows": windows}
        (root / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n",
                                             encoding="utf-8")
        if output.exists():
            raise BridgeError("Output destination appeared while building; refusing overwrite.")
        root.rename(output)
        return manifest
    finally:
        if root.exists():
            shutil.rmtree(root)

def load(root: Path) -> dict:
    try:
        m = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
        if m["schema"] != SCHEMA_VERSION or not isinstance(m["windows"], list) or not m["windows"]:
            raise BridgeError("Unsupported or empty manifest.")
    except (OSError, KeyError, TypeError, ValueError) as e:
        raise BridgeError("Cannot read a supported manifest.") from e
    return m

def verify(root: Path) -> dict:
    m = load(root)
    expected_start = 0
    frames = 0
    samples = 0
    previous_frame = -1
    for i, w in enumerate(m["windows"]):
        if w["index"] != i or abs(w["start_seconds"] - expected_start) > 1e-8:
            raise BridgeError("Non-contiguous windows.")
        if w["end_seconds"] <= w["start_seconds"]:
            raise BridgeError("Invalid window duration.")
        if w["audio_samples"] != round((w["end_seconds"]-w["start_seconds"])*m["sample_rate"]):
            raise BridgeError("Inconsistent audio duration.")
        path = safe_asset(root, w["audio"])
        with wave.open(str(path), "rb") as a:
            if (a.getnframes(), a.getframerate(), a.getnchannels(), a.getsampwidth()) != (
                    w["audio_samples"], m["sample_rate"], m["channels"], 2):
                raise BridgeError("WAV header does not match manifest.")
        samples += w["audio_samples"]
        for f in w["frames"]:
            if not (w["start_seconds"] <= f["time_seconds"] < w["end_seconds"]
                    and f["time_seconds"] > previous_frame):
                raise BridgeError("Invalid frame ordering or timestamp.")
            safe_asset(root, f)
            previous_frame = f["time_seconds"]
            frames += 1
        expected_start = w["end_seconds"]
    if abs(expected_start - m["duration_seconds"]) > 1e-8:
        raise BridgeError("Final window does not reach declared duration.")
    return {"windows": len(m["windows"]), "frames": frames, "audio_samples": samples,
            "duration_seconds": expected_start, "verified": True}

def select_batch(root: Path, start_index: int, count: int, max_bytes: int) -> list[dict]:
    """Choose whole consecutive windows with no missing frames/audio.
    Budget estimates serialized media payload incl. Base64 and conservative metadata overhead.
    """
    if type(start_index) is not int or type(count) is not int or not (1 <= count <= 12):
        raise BridgeError("Count must be an integer from 1 to 12.")
    if type(max_bytes) is not int or not 1 <= max_bytes <= 100_000_000:
        raise BridgeError("Invalid transport budget.")
    m = load(root)
    windows = m["windows"]
    if not 0 <= start_index < len(windows):
        raise BridgeError("Start window is outside the manifest.")
    total = 4096
    selected = []
    for w in windows[start_index:start_index + count]:
        items = [w["audio"], *w["frames"]]
        estimate = 4096 + sum(4 * ((a["bytes"] + 2)//3) + 1024 for a in items)
        if total + estimate > max_bytes:
            if not selected:
                raise BridgeError("The first complete window exceeds the transport budget; "
                                  "increase budget or prepare shorter windows.")
            break
        for a in items:
            safe_asset(root, a)
        selected.append(w)
        total += estimate
    return selected
