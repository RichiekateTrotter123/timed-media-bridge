"""Generate a rights-safe test fixture locally. No recorded music or external material."""
import argparse
from pathlib import Path
import subprocess

parser = argparse.ArgumentParser()
parser.add_argument("output", type=Path)
parser.add_argument("--seconds", type=int, default=24)
args = parser.parse_args()
args.output.parent.mkdir(parents=True, exist_ok=True)
if args.output.exists() or not 1 <= args.seconds <= 600:
    raise SystemExit("Use a new output file and an integer duration of 1–600 seconds.")
# A moving synthetic test pattern and isolated, brief alignment pulses, not music.
subprocess.run(["ffmpeg","-nostdin","-hide_banner","-loglevel","error",
                "-f","lavfi","-i",f"testsrc2=size=1280x720:rate=30:duration={args.seconds}",
                "-f","lavfi","-i",f"aevalsrc=if(lt(mod(t\\,4)\\,0.06)\\,0.12*sin(2*PI*880*t)\\,0):s=48000:d={args.seconds}",
                "-c:v","libx264","-pix_fmt","yuv420p","-preset","fast","-crf","18",
                "-c:a","aac","-b:a","128k","-shortest",str(args.output)],check=True)
