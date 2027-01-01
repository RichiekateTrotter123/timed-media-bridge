import copy
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import wave
from timed_media_bridge.core import BridgeError, prepare, load, verify, select_batch

@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg required")
class BridgeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.tmp.name)
        cls.source = cls.root / "sample.mp4"
        script = Path(__file__).resolve().parents[1] / "examples" / "generate_demo.py"
        subprocess.run([sys.executable,str(script),str(cls.source),"--seconds","13"],check=True)
        cls.bundle = cls.root / "bundle"
        cls.manifest = prepare(cls.source,cls.bundle,window_seconds=4,frame_step=2)
    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_exact_contiguous_audio_and_partial_window(self):
        v = verify(self.bundle)
        self.assertEqual(v["windows"],4)
        self.assertAlmostEqual(v["duration_seconds"],13,places=2)
        self.assertEqual(v["audio_samples"],13*24000)
        self.assertEqual([w["audio_samples"] for w in self.manifest["windows"]],
                         [96000,96000,96000,24000])
        self.assertEqual([w["start_seconds"] for w in self.manifest["windows"]],[0,4,8,12])

    def test_frame_grid_and_payload(self):
        v = verify(self.bundle)
        self.assertEqual(v["frames"],7)
        times = [f["time_seconds"] for w in self.manifest["windows"] for f in w["frames"]]
        self.assertEqual(times,[0,2,4,6,8,10,12])
        self.assertEqual(len({f["sha256"] for w in self.manifest["windows"] for f in w["frames"]}),7)

    def test_audio_alignment_pulses(self):
        for w in self.manifest["windows"]:
            with wave.open(str(self.bundle/w["audio"]["path"]),"rb") as a:
                raw = a.readframes(a.getnframes())
            data = struct.unpack("<"+"h"*(len(raw)//2),raw)
            self.assertGreater(max(abs(v) for v in data[:2400]),1000)
            self.assertLess(max(abs(v) for v in data[4800:12000]),300)

    def test_actual_frame_pts_and_delayed_audio(self):
        src=self.root/"offset.mkv"
        subprocess.run(["ffmpeg","-nostdin","-hide_banner","-loglevel","error",
                        "-f","lavfi","-i","testsrc2=size=320x240:rate=30000/1001:duration=5",
                        "-itsoffset","1","-f","lavfi","-i",
                        "aevalsrc=if(lt(t\\,0.06)\\,0.12*sin(2*PI*880*t)\\,0):s=24000:d=4",
                        "-c:v","libx264","-c:a","pcm_s16le",str(src)],check=True)
        dst=self.root/"offset-bundle"
        m=prepare(src,dst,window_seconds=2,frame_step=1)
        self.assertTrue(verify(dst)["verified"])
        frames=[f for w in m["windows"] for f in w["frames"]]
        self.assertGreater(frames[1]["time_seconds"],1.0)
        self.assertLess(frames[1]["time_seconds"],1.04)
        with wave.open(str(dst/m["windows"][0]["audio"]["path"]),"rb") as a:
            data=struct.unpack("<"+"h"*a.getnframes(), a.readframes(a.getnframes()))
        self.assertLess(max(abs(v) for v in data[:20000]),10)
        self.assertGreater(max(abs(v) for v in data[24000:26400]),1000)

    def test_complete_batches_and_budget(self):
        selection=select_batch(self.bundle,0,3,8_000_000)
        self.assertEqual([w["index"] for w in selection],[0,1,2])
        size=lambda w:4096+sum(4*((a["bytes"]+2)//3)+1024 for a in [w["audio"],*w["frames"]])
        clipped=select_batch(self.bundle,0,3,4096+size(selection[0]))
        self.assertEqual(len(clipped),1)
        self.assertEqual(clipped[0],selection[0])
        with self.assertRaises(BridgeError):
            select_batch(self.bundle,0,3,100)
        self.assertEqual([w["index"] for w in select_batch(self.bundle,3,12,8_000_000)],[3])

    def test_reject_out_of_range(self):
        for start,count in [(-1,1),(4,1),(0,0),(0,13)]:
            with self.assertRaises(BridgeError):
                select_batch(self.bundle,start,count,8_000_000)

    def test_no_overwrite(self):
        with self.assertRaises(BridgeError):
            prepare(self.source,self.bundle)
        self.assertTrue(verify(self.bundle)["verified"])

    def test_corrupted_payload_detected(self):
        dest=self.root/"corrupt"
        shutil.copytree(self.bundle,dest)
        f=dest/self.manifest["windows"][0]["audio"]["path"]
        old=f.read_bytes()
        f.write_bytes(old[:-1]+bytes([old[-1]^1]))
        with self.assertRaises(BridgeError):
            verify(dest)
        with self.assertRaises(BridgeError):
            select_batch(dest,0,1,8_000_000)

    def test_path_traversal_rejected(self):
        dest=self.root/"unsafe"
        shutil.copytree(self.bundle,dest)
        m=copy.deepcopy(self.manifest)
        m["windows"][0]["audio"]["path"]="../sample.mp4"
        (dest/"manifest.json").write_text(json.dumps(m))
        with self.assertRaises(BridgeError):
            select_batch(dest,0,1,8_000_000)

    def test_manifest_no_source_path(self):
        self.assertNotIn(str(self.source),json.dumps(self.manifest))
        self.assertNotIn(self.source.name,json.dumps(self.manifest))

    def test_mcp_stdio_integration(self):
        import importlib.util
        if not importlib.util.find_spec("mcp"):
            self.skipTest("Optional MCP package unavailable")
        import asyncio
        import base64
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
        async def test():
            std=StdioServerParameters(command=sys.executable,args=["-m","timed_media_bridge",
                "serve",str(self.bundle),"--max-bytes","8000000"])
            async with stdio_client(std) as (read,write):
                async with ClientSession(read,write) as session:
                    await session.initialize()
                    ts=await session.list_tools()
                    self.assertEqual({t.name for t in ts.tools},{"media_manifest","read_media_batch"})
                    mf=await session.call_tool("media_manifest",{})
                    self.assertFalse(mf.isError)
                    self.assertEqual(json.loads(mf.content[0].text)["window_count"],4)
                    b=await session.call_tool("read_media_batch",{"start_index":0,"count":2})
                    self.assertFalse(b.isError)
                    self.assertEqual(json.loads(b.content[0].text)["next_index"],2)
                    self.assertEqual(sum(c.type=="audio" for c in b.content),2)
                    self.assertEqual(sum(c.type=="image" for c in b.content),4)
                    aud=[c for c in b.content if c.type=="audio"][0]
                    self.assertEqual(base64.b64decode(aud.data),
                         (self.bundle/self.manifest["windows"][0]["audio"]["path"]).read_bytes())
                    invalid=await session.call_tool("read_media_batch",{"start_index":999,"count":1})
                    self.assertTrue(invalid.isError)
        asyncio.run(test())

if __name__ == "__main__":
    unittest.main()
