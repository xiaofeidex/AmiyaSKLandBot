"""Only keep the channel's display fields. Never store the login envelope or account flags."""

import re
from typing import Any
from collections.abc import Iterable

from pydantic import BaseModel, Field

MARKUP = re.compile(r"(\[c=#[0-9a-fA-F]{6}\]|\[/c\]|:[\w-]{1,64}:)")


class Person(BaseModel):
    name: str = Field(min_length=1)
    avatar: str = ""


class Asset(BaseModel):
    type: str
    url: str = ""
    name: str | None = None
    coverUrl: str | None = None


class Post(BaseModel):
    id: str = Field(min_length=1, max_length=128)
    type: str = Field(min_length=1)
    author: Person
    content: str
    assets: list[Asset]
    title: str | None = None
    likedBy: list[Person] = Field(default_factory=list)
    emojis: dict[str, str] = Field(default_factory=dict)

    @property
    def pictures(self) -> list[str]:
        if self.type == "pic":
            return [a.url for a in self.assets if a.type in ("pic", "image")]
        if self.type == "music":
            return [a.coverUrl or "" for a in self.assets if a.type == "music"]
        return []

    def tokens(self) -> Iterable[dict[str, str]]:
        colors = [""]
        for token in MARKUP.split(self.content):
            if token.startswith("[c=") and MARKUP.fullmatch(token):
                colors.append(token[3:-1])
            elif token == "[/c]":
                if len(colors) > 1:
                    colors.pop()
            elif token.startswith(":") and token.endswith(":") and token[1:-1] in self.emojis:
                yield {"image": self.emojis[token[1:-1]]}
            elif token:
                yield {"text": token, "color": colors[-1]}

    def images(self) -> list[str]:
        pictures = self.pictures
        if self.type not in {"pic", "music", "text"} or (self.type != "text" and not pictures):
            raise ValueError("无法完整展示此类型的动态")
        if self.type == "pic" and len(pictures) != len(self.assets):
            raise ValueError("动态包含未知图片类型")
        return list(dict.fromkeys([self.author.avatar, *pictures, *self.emojis.values()]))


def normalize(raw: dict[str, Any], emojis: dict[str, str]) -> Post:
    post = Post(**raw)
    post.emojis = {k: emojis[k] for k in re.findall(r":([\w-]{1,64}):", post.content) if k in emojis}
    if post.type == "music":
        for asset in post.assets:
            if asset.type == "music":
                asset.coverUrl = asset.coverUrl or raw.get("coverUrl")
    if not post.title and post.type == "text":
        post.title = (raw.get("coverParams") or {}).get("coordinateText")
    return post
