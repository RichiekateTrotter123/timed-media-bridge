"""Optional stdio MCP server. Only a user-selected, prepared bundle is exposed."""
import asyncio
import base64
import json
from pathlib import Path
from .core import load, safe_asset, select_batch, verify

def serve(root: Path, max_bytes: int = 8_000_000):
    from mcp.server.lowlevel import Server
    from mcp.server.stdio import stdio_server
    from mcp.types import Tool, TextContent, AudioContent, ImageContent
    root = root.resolve()
    verify(root)
    server = Server("timed-media-bridge")
    manifest = load(root)

    @server.list_tools()
    async def tools():
        return [
            Tool(name="media_manifest", description="Technical manifest only; no interpretation.",
                 inputSchema={"type":"object","properties":{},"additionalProperties":False}),
            Tool(name="read_media_batch",
                 description="Read consecutive complete windows, as WAV and timestamped JPEGs. "
                             "Delivery is not evidence that a model perceived the media.",
                 inputSchema={"type":"object","properties":{
                     "start_index":{"type":"integer","minimum":0},
                     "count":{"type":"integer","minimum":1,"maximum":12}},
                     "required":["start_index","count"],"additionalProperties":False})
        ]

    @server.call_tool()
    async def call(name, arguments):
        def txt(data):
            return TextContent(type="text", text=json.dumps(data, ensure_ascii=False))
        def payload(path):
            return base64.b64encode(path.read_bytes()).decode("ascii")
        if name == "media_manifest":
            return [txt({k:v for k,v in manifest.items() if k != "windows"} |
                        {"window_count":len(manifest["windows"]),
                         "frame_count":sum(len(w["frames"]) for w in manifest["windows"])})]
        if name != "read_media_batch":
            raise ValueError(f"Unknown tool: {name}")
        batch = select_batch(root, arguments["start_index"], arguments["count"], max_bytes)
        blocks = [txt({"requested_count":arguments["count"],"actual_count":len(batch),
                       "start_index":batch[0]["index"],"next_index":batch[-1]["index"]+1,
                       "end_of_media":batch[-1]["index"]+1 == len(manifest["windows"]),
                       "timestamp_kind":manifest["frame_timestamp_kind"]})]
        for w in batch:
            blocks.append(txt({"window":w["index"],"start_seconds":w["start_seconds"],
                               "end_seconds":w["end_seconds"],"audio_samples":w["audio_samples"],
                               "end_padding_samples":w["end_padding_samples"]}))
            blocks.append(AudioContent(type="audio", mimeType="audio/wav",
                                       data=payload(safe_asset(root,w["audio"]))))
            for f in w["frames"]:
                blocks.append(txt({"frame_time_seconds":f["time_seconds"]}))
                blocks.append(ImageContent(type="image", mimeType="image/jpeg",
                                           data=payload(safe_asset(root,f))))
        return blocks

    async def start():
        async with stdio_server() as (read, write):
            await server.run(read, write, server.create_initialization_options())
    asyncio.run(start())
