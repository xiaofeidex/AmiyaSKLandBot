"""Download a channel music asset without login headers. Only retain the short voice preview."""

import re
import asyncio
import hashlib
import subprocess

import httpx

from .content import Post
from .render import CDN, ROOT, atomic_write


def clip(data: bytes) -> bytes:
    # Force MP3 input via stdin. ffmpeg has no network or local-file protocol access.
    result = subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-protocol_whitelist",
            "pipe",
            "-f",
            "mp3",
            "-i",
            "pipe:0",
            "-t",
            "30",
            "-map",
            "0:a:0",
            "-vn",
            "-map_metadata",
            "-1",
            "-af",
            "afade=t=out:st=29:d=1",
            "-ac",
            "1",
            "-ar",
            "24000",
            "-b:a",
            "64k",
            "-codec:a",
            "libmp3lame",
            "-f",
            "mp3",
            "pipe:1",
        ],
        input=data,
        capture_output=True,
        timeout=40,
        check=True,
    )
    if len(result.stdout) < 1000:
        raise ValueError("试听生成失败")
    return result.stdout


async def preview(post: Post) -> bytes:
    url = next(a.url for a in post.assets if a.type == "music")
    if not url.startswith(CDN) or not re.fullmatch(r"(?:imports/)?post-music/(?:v1/)?[\w-]+\.mp3", url[len(CDN) :]):
        raise ValueError("音频来源异常")
    path = ROOT / "audio" / (hashlib.sha256(url.encode()).hexdigest() + ".mp3")
    if path.is_file():
        return await asyncio.to_thread(path.read_bytes)
    data = bytearray()
    async with httpx.AsyncClient(timeout=20, follow_redirects=False) as client:
        async with client.stream("GET", url) as response:
            response.raise_for_status()
            async for chunk in response.aiter_bytes():
                if len(data) + len(chunk) > 64 * 1024 * 1024:
                    raise ValueError("音频过大")
                data.extend(chunk)
    voice = await asyncio.to_thread(clip, bytes(data))
    await asyncio.to_thread(atomic_write, path, voice)
    return voice
