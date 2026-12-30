import json
import os
import time
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any

from astrbot.api import logger

from .config import PluginConfig
from .model import Comment, Post

_FILE_NAME = "self_comments.json"
_MAX_RECORDS = 200
_RECENT_LIMIT = 5
_EXCERPT_LENGTH = 60


def _excerpt(text: str, limit: int = _EXCERPT_LENGTH) -> str:
    """Collapse whitespace and cap a post preview for records and prompts."""
    cleaned = " ".join((text or "").split())
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: limit - 1].rstrip() + "…"


@dataclass
class SelfComment:
    """A comment or reply published by the signed-in QQ Space account."""

    uin: int
    post_ref: str
    post_author: str
    post_excerpt: str
    content: str
    created_at: int
    umo: str | None = None
    comment_tid: int | str | None = None
    kind: str = "comment"

    @classmethod
    def from_dict(cls, raw: Any) -> "SelfComment":
        """Build a record from persisted JSON, rejecting malformed entries."""
        if not isinstance(raw, dict):
            raise ValueError("record must be an object")
        content = str(raw["content"]).strip()
        if not content:
            raise ValueError("record content is empty")
        umo = raw.get("umo")
        return cls(
            uin=int(raw.get("uin") or 0),
            post_ref=str(raw.get("post_ref") or ""),
            post_author=str(raw.get("post_author") or ""),
            post_excerpt=str(raw.get("post_excerpt") or ""),
            content=content,
            created_at=int(raw.get("created_at") or 0),
            umo=umo if isinstance(umo, str) else None,
            comment_tid=raw.get("comment_tid"),
            kind=str(raw.get("kind") or "comment"),
        )


class SelfCommentMemory:
    """Persist and recall comments the signed-in account published."""

    def __init__(self, config: PluginConfig):
        self.cfg = config
        self.path = config.data_dir / _FILE_NAME
        self._records: list[SelfComment] = self._load()

    def _load(self) -> list[SelfComment]:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return []
        except Exception as exc:
            logger.warning(
                "Could not read QQ Space comment memory %s: %s", self.path, exc
            )
            return []
        if not isinstance(raw, list):
            logger.warning("QQ Space comment memory %s is not a list", self.path)
            return []
        records: list[SelfComment] = []
        for item in raw:
            try:
                records.append(SelfComment.from_dict(item))
            except (KeyError, TypeError, ValueError):
                continue
        return records[-_MAX_RECORDS:]

    def _save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temp_path = self.path.with_name(f"{self.path.name}.tmp")
            temp_path.write_text(
                json.dumps(
                    [asdict(record) for record in self._records],
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
            os.replace(temp_path, self.path)
        except OSError as exc:
            logger.warning(
                "Could not save QQ Space comment memory %s: %s", self.path, exc
            )

    def record(
        self,
        post: Post,
        comment: Comment,
        *,
        umo: str | None = None,
        kind: str = "comment",
    ) -> SelfComment:
        """Store a successfully published comment or reply."""
        record = SelfComment(
            uin=comment.uin,
            post_ref=post.reference or str(post.tid or ""),
            post_author=post.show_name or post.name or str(post.uin or ""),
            post_excerpt=_excerpt(post.text or post.rt_con or ""),
            content=comment.content.strip(),
            created_at=comment.create_time or int(time.time()),
            umo=umo,
            comment_tid=comment.tid,
            kind=kind,
        )
        self._records.append(record)
        if len(self._records) > _MAX_RECORDS:
            del self._records[: len(self._records) - _MAX_RECORDS]
        self._save()
        return record

    def for_post(
        self, post_ref: str, uin: int | None = None
    ) -> list[SelfComment]:
        """Return records published under one post, oldest first."""
        if not post_ref:
            return []
        return [
            record
            for record in self._records
            if record.post_ref == post_ref and (uin is None or record.uin == uin)
        ]

    def has_commented(self, post_ref: str, uin: int | None = None) -> bool:
        """Check whether the account already published under a post."""
        return bool(self.for_post(post_ref, uin))

    def recent(self, limit: int = _RECENT_LIMIT) -> list[SelfComment]:
        """Return the most recent records, oldest first."""
        if limit <= 0:
            return []
        return self._records[-limit:]

    def context_block(self, limit: int = _RECENT_LIMIT) -> str:
        """Format recent records as a system-prompt section for chat."""
        records = self.recent(limit)
        if not records:
            return ""
        lines: list[str] = []
        for record in records:
            try:
                when = datetime.fromtimestamp(
                    record.created_at, self.cfg.timezone
                ).strftime("%Y-%m-%d %H:%M")
            except (OverflowError, OSError, ValueError):
                when = ""
            target = record.post_author or "好友"
            if record.post_ref:
                target = f"{target}（{record.post_ref}）"
            excerpt = f"「{record.post_excerpt}」" if record.post_excerpt else ""
            action = "回复了" if record.kind == "reply" else "评论了"
            prefix = f"{when} " if when else ""
            lines.append(
                f"- {prefix}你{action}{target}的说说{excerpt}，内容：{record.content}"
            )
        return (
            "# 你在 QQ 空间的近期评论\n"
            "以下是你（机器人账号）最近在 QQ 空间发表过的评论记录，"
            "被问起自己评论过什么时请依据这些记录回答：\n" + "\n".join(lines)
        )
