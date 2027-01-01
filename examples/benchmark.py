"""Reproduce the two controlled synthetic fixture size/coverage checks."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
from timed_media_bridge.core import prepare, verify

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    args.directory.mkdir(parents=True, exist_ok=True)
    records = []
    for seconds, window in ((24,4), (120,10)):
        source = args.directory / f"synthetic-{seconds}s.mp4"
        bundle = args.directory / f"bundle-{seconds}s"
        subprocess.run([sys.executable,str(Path(__file__).with_name("generate_demo.py")),
                        str(source),"--seconds",str(seconds)],check=True)
        prepare(source,bundle,window_seconds=window,frame_step=2)
        result = verify(bundle)
        source_size = source.stat().st_size
        bundle_size = sum(f.stat().st_size for f in bundle.rglob("*") if f.is_file())
        result.update(input_bytes=source_size,bundle_bytes=bundle_size,
                      ratio=round(source_size/bundle_size,3),
                      reduction_percent=round(100*(1-bundle_size/source_size),2),
                      source_format="Synthetic 1280x720 H.264 + AAC")
        records.append(result)
    print(json.dumps(records,indent=2))

if __name__ == "__main__":
    main()
