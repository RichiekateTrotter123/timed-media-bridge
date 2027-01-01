# Timed Media Bridge

Version 0.1.0

A local tool for researchers and artists who need to give a multimodal AI access to long audiovisual material without substituting a transcript or a generated summary for the media itself.

## What it does

- Accepts a local video with audio; converts audio to timestamped PCM WAV blocks and samples visual frames on a regular timeline.
- Records contiguous windows, decoded frame timestamps, audio sample counts and SHA-256 integrity hashes.
- Returns complete consecutive windows in bounded batches through an optional standard-I/O Model Context Protocol (MCP) server. It reduces the *number* of windows when a request would exceed the payload estimate; it does not omit audio or frames inside a granted window.
- Works locally with FFmpeg and Python. No API key, external model, transcription, remote server, or fee required for preparation. The separate AI client may have its own costs and limits.
- Never requires the release of a user's footage, notes or creative output. Use material you have the right to process. The demo is generated from code.

## Quick start

Requirements: Python 3.11+, FFmpeg and ffprobe on PATH. The optional MCP server uses the Python MCP package with audio-content support. No network is used by the core tool.

From the repository root:

```sh
python examples/generate_demo.py demo/source.mp4
python -m timed_media_bridge prepare demo/source.mp4 demo/bundle --window 4 --frame-step 2
python -m timed_media_bridge verify demo/bundle
python -m timed_media_bridge batch demo/bundle --start 0 --count 3
python -m unittest discover -s tests -v
```

Install the optional MCP support in an isolated virtual environment, then launch the local server:

```sh
python -m pip install '.[mcp]'
python -m timed_media_bridge serve demo/bundle
```

Configure any compatible local MCP client to run that command over stdio with the absolute path to the chosen bundle. The server exposes only that bundle and only two read-only tools: `media_manifest`, `read_media_batch`. The latter returns actual WAV and JPEG content and the next sequential index. Client support for audio and image content varies; if a client cannot consume raw audio, do not claim that it did. This local reference implementation has no remote hosted integration.

## Limits and scientific integrity

Sampling is not full-motion viewing: brief visual events can be missed; the first available decoded frame in each nonempty sampling interval is selected and its presentation timestamp (PTS) recorded relative to the normalized timeline. Empty sampling intervals may contain no frame. No synthetic repeated frames are added. Audio is decoded, resampled, optionally downmixed and split; its waveform is not claimed to be bit-identical to the source. It may have silence inserted for source gaps/padding, and final padding is recorded. Original video and source audio remain untouched. Frame sampling and compression settings should be selected for the research question. The complete files, windows and hashes support technical verification; successful delivery does not establish a client’s interpretation accuracy.

The initial benchmark is a controlled synthetic audiovisual fixture, not evidence that every film will compress by the same ratio. Actual bundle size includes audio files, frame images, and the manifest. The model's token usage is distinct from byte size and has not been measured here.

The first version uses one audio and one non-cover video stream; it does not automatically select language tracks, handle arbitrary containers/playlists/network inputs, or expose arbitrary paths. Run only on trusted local media in an appropriately sandboxed environment: FFmpeg is an external parser. There is no authentication in the local stdio server; do not expose it on a network. Transport budgets are conservative estimates, not a guarantee of any specific client's limits.

## Dependencies and data handling

Python and its standard library, FFmpeg/ffprobe, the optional MCP Python SDK, and the optional build tools are installed separately; their code and executables are not included in this repository. FFmpeg has LGPL/GPL components depending on its build ([license details](https://ffmpeg.org/legal.html)); the [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk/blob/main/LICENSE) and setuptools declare MIT licensing. Their respective licenses apply independently.

The core processes files locally, but a separate AI client receiving the resulting batch may transmit its contents elsewhere. Treat source-derived frames, decoded audio, source fingerprints and media metadata as sensitive when appropriate. Do not send them to a client or service without permission.

## Third-party permissions and legal compliance

Users are responsible for obtaining, maintaining in force, and complying with any applicable third-party licenses, authorizations, permits, consents, and other permissions required for their particular use of this software or processing of media, including applicable rights in input and output materials. The MIT license for this software does not supply those permissions or relieve users of applicable legal obligations.

This responsibility applies specifically to audiovisual and other creative works supplied as input, including films, recorded performances, photographs, and contemporary or commercially distributed works. Public availability, free viewing, purchase, or subscription access does not by itself establish permission to reproduce, extract, process, or transmit a work to an AI service. Users must establish a lawful basis for their specific use, including any applicable statutory exceptions, and are responsible for the media they supply and any downstream transmission, use, or distribution. This software provides no rights clearance and does not grant rights in third-party content.

## Maintenance and sustainability

Open-source access is not a guarantee of perpetual maintenance. Continued development, compatibility testing, security review, and user support require time and computational resources. This project is maintained on a best-effort basis, subject to available resources; no commitment to ongoing updates, support response times, or paid computing services is made.

The code already released under MIT remains available under its license. Community contributions and sustainable, long-term support for maintenance are welcome. The core tool is designed to operate locally without a paid inference service, so users can continue to run and adapt it independently of any temporary sponsorship or subscription.

## Responsible use

Timed Media Bridge is offered as a contribution to an open research community committed to the well-being of all living beings. We encourage the following practices:

- Respect the privacy, dignity, and informed consent of the people represented in media.
- Process only material you are authorized to access and use; respect authorship and applicable rights.
- Do not use the tool to facilitate piracy, copyright infringement, or unauthorized reproduction or distribution of creative works.
- Avoid using this tool to facilitate unlawful surveillance, harassment, deception, coercion, cruelty, or harm to any living being.
- Keep sensitive media local where possible, and share only what is needed for the legitimate research task.

These principles express the project's ethical position and are recommendations, not additional restrictions to the MIT license. The tool does not determine the legality or ethical suitability of material or downstream uses.

License: MIT for this standalone software only (see LICENSE). This license does not grant rights to any input media or third-party content.

## Reproducible checks

The recorded Linux / Python 3.12 / FFmpeg 7.1.6 / Python MCP SDK 1.29.0 run passed 11 tests, including actual non-integer visual frame PTS, a deliberately delayed audio stream, a partial last window, bounded complete batches, manifest traversal and corrupt payload rejection, and an end-to-end stdio MCP session validating the returned WAV bytes and JPEG count.

On two generated H.264/AAC fixtures, a 24-second source (14,385,244 bytes) became 1,365,589 bytes (90.51% smaller; 6 windows, 12 frames). A 120-second source (71,933,647 bytes) became 6,819,397 bytes (90.52% smaller; 12 windows, 60 frames). Source compression settings and content strongly affect these numbers; this is temporal sampling, not lossless video compression.

Re-run these benchmarks from the repository root with:

```sh
python -m examples.benchmark demo/reproduction
```

Related projects include [video-understanding-mcp](https://github.com/kwacky1/video-understanding-mcp) (bounded video evidence and transcription), [video-tools-mcp](https://github.com/video-context/video-tools-mcp) (FFmpeg scene/video utilities), and [media-mcp](https://github.com/riqvip/media-mcp) (separate provider-based media analysis). This project's particular design choice is direct time-indexed audio and images in repeatable complete batches, without requiring a second model or interpreting the material on the server. It is not a claim to have invented video sampling or MCP.
