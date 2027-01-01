# Contributing

The goal is simple, independently verifiable audiovisual delivery for multimodal research.

Please report reproducible bugs with the operating system, Python and FFmpeg versions, command line, and a synthetic or rights-cleared reproducer. Do not send private research records, media files, or credentials. Include expected and actual frame count, timestamps and audio duration when relevant.

To run the tests:

```sh
python -m pip install '.[mcp]'
python -m unittest discover -s tests -v
```

Priority improvements for real users:
- additional file/container and language-track selection support;
- client capability checks and explicit behavior when native audio is unsupported;
- a stronger batch-size estimator and streaming preparation for very long media;
- independent timestamp validation on variable-rate and unusual stream-offset inputs;
- packaging, accessibility and examples for other platforms.

Contributions must be code or rights-cleared assets that the contributor is authorized to license. Contributions to this software are licensed under MIT.
