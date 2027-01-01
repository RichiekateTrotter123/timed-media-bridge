import argparse
import json
from pathlib import Path
import sys
from .core import BridgeError, prepare, verify, load, select_batch

def main():
    parser = argparse.ArgumentParser(description="Prepare and inspect local audiovisual bundles.")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("prepare")
    p.add_argument("source", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--window", type=int, default=10)
    p.add_argument("--frame-step", type=int, default=2)
    p.add_argument("--width", type=int, default=640)
    p.add_argument("--sample-rate", type=int, default=24000)
    p.add_argument("--channels", type=int, default=1)
    p.add_argument("--jpeg-quality", type=int, default=4)
    for command in ("verify", "manifest", "batch", "serve"):
        p2 = sub.add_parser(command)
        p2.add_argument("bundle", type=Path)
        if command in ("batch", "serve"):
            p2.add_argument("--max-bytes", type=int, default=8_000_000)
        if command == "batch":
            p2.add_argument("--start", type=int, default=0)
            p2.add_argument("--count", type=int, default=1)
    a = parser.parse_args()
    try:
        if a.command == "prepare":
            prepare(a.source, a.output, window_seconds=a.window, frame_step=a.frame_step,
                    width=a.width, sample_rate=a.sample_rate, channels=a.channels,
                    jpeg_quality=a.jpeg_quality)
            result = verify(a.output)
        elif a.command == "verify":
            result = verify(a.bundle)
        elif a.command == "manifest":
            result = load(a.bundle)
        elif a.command == "batch":
            result = select_batch(a.bundle, a.start, a.count, a.max_bytes)
        else:
            from .server import serve
            serve(a.bundle, a.max_bytes)
            return
        print(json.dumps(result, indent=2))
    except (BridgeError, OSError, ImportError) as e:
        print(f"Error: {e}", file=sys.stderr)
        raise SystemExit(1) from e

if __name__ == "__main__":
    main()
