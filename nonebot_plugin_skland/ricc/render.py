"""Prepare self-contained cards. The browser never accesses the channel or its CDN."""

import io
import re
import base64
import hashlib
import asyncio
from uuid import uuid4
from pathlib import Path

import httpx
from PIL import Image
from jinja2 import Template, StrictUndefined

from .content import Post
from .history import HistoryItem
from ..compact import open_html_page
from ..config import CACHE_DIR, TEMPLATES_DIR, config

CDN = "https://web.hycdn.cn/arknights/webview/communication_channel/"
PROFILES = {
    "avatars": "w96",
    "character-avatar": "w96",
    "emoji": "w128",
    "emojis": "w128",
    "images": "h1440",
    "post-image": "h1440",
    "text-cover": "h1440",
    "text-covers": "h1440",
}
LIMIT = 12 * 1024 * 1024
ROOT = CACHE_DIR / "ricc"


def variant(url: str) -> str:
    if not url.startswith(CDN):
        raise ValueError("图片来源异常")
    match = re.fullmatch(r"(?:imports/)?([\w-]+)/(?:v1/)?([\w-]+)\.(png|jpg|jpeg|webp)", url[len(CDN) :])
    if not match or match[1] not in PROFILES:
        raise ValueError("图片路径异常")
    if "/v1/" not in url:
        return url
    stem = re.sub(r"-[wh]\d+$", "", match[2])
    ext = "jpg" if match[3] == "jpeg" else match[3]
    return f"{url.rsplit('/', 1)[0]}/{stem}-{PROFILES[match[1]]}.{ext}"


def data_uri(blob: bytes) -> str:
    if len(blob) > LIMIT:
        raise ValueError("图片过大")
    with Image.open(io.BytesIO(blob)) as im:
        if im.format not in {"PNG", "JPEG", "WEBP"} or im.width * im.height > 24000000:
            raise ValueError("图片格式或尺寸异常")
        mime = im.get_format_mimetype()
        im.load()
    return f"data:{mime};base64,{base64.b64encode(blob).decode()}"


def atomic_write(path: Path, blob: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f".{uuid4().hex}.part")
    try:
        tmp.write_bytes(blob)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


async def get_image(client: httpx.AsyncClient, original: str) -> str:
    url = variant(original)
    path = ROOT / "media" / hashlib.sha256(url.encode()).hexdigest()
    if path.is_file():
        try:
            return await asyncio.to_thread(data_uri, path.read_bytes())
        except (OSError, ValueError):
            path.unlink(missing_ok=True)
    data = bytearray()
    async with client.stream("GET", url, follow_redirects=False) as response:
        response.raise_for_status()
        if not response.headers.get("Content-Type", "").startswith("image/"):
            raise ValueError("媒体类型异常")
        async for chunk in response.aiter_bytes():
            if len(data) + len(chunk) > LIMIT:
                raise ValueError("图片过大")
            data.extend(chunk)
    uri = await asyncio.to_thread(data_uri, bytes(data))
    await asyncio.to_thread(atomic_write, path, bytes(data))
    return uri


def build_html(post: Post, images: dict[str, str]) -> str:
    template = Template(
        (TEMPLATES_DIR / "ricc.html.jinja2").read_text(encoding="utf8"), autoescape=True, undefined=StrictUndefined
    )
    return template.render(
        post=post,
        tokens=list(post.tokens()),
        images=images,
    )


async def screenshot(html: str, width: int = 720) -> bytes:
    async with open_html_page(
        html,
        template_path=TEMPLATES_DIR.resolve().as_uri(),
        wait_until="load",
        base_url=TEMPLATES_DIR.resolve().as_uri(),
        device_scale_factor=1.5,
        viewport={"width": width, "height": 1},
    ) as page:
        await page.evaluate("""async () => {
            await document.fonts.ready;
            if ([...document.fonts].some(f => f.status !== "loaded")) throw new Error("Missing channel font");
            await Promise.all([...document.images].map(img => img.decode()));
            if (document.body.scrollHeight > 10000) throw new Error("Card too tall");
        }""")
        return await page.screenshot(type="png", full_page=True, timeout=config.render_timeout)


async def render(post: Post) -> bytes:
    key = hashlib.sha256(("v1:" + post.id).encode()).hexdigest()
    path = ROOT / "cards" / f"{key}.png"
    if path.is_file():
        return await asyncio.to_thread(path.read_bytes)
    images = {}
    async with httpx.AsyncClient(timeout=15) as client:
        for url in post.images():
            images[url] = await get_image(client, url)
    result = await asyncio.wait_for(screenshot(build_html(post, images)), config.render_timeout / 1000)
    if len(result) > LIMIT:
        raise ValueError("卡片过大")
    await asyncio.to_thread(atomic_write, path, result)
    return result


def build_history_html(items: list[HistoryItem]) -> str:
    template = Template(
        (TEMPLATES_DIR / "ricc_history.html.jinja2").read_text(encoding="utf8"),
        autoescape=True,
        undefined=StrictUndefined,
    )
    return template.render(items=items)


async def render_history(items: list[HistoryItem]) -> bytes:
    return await screenshot(build_history_html(items), width=760)
