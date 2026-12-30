"""Tests for persisted self-comments and prompt context."""

from datetime import datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from astrbot.core.platform.sources.aiocqhttp.aiocqhttp_message_event import (
    AiocqhttpMessageEvent,
)
from astrbot.core.provider.entities import LLMResponse
from astrbot.core.provider.provider import Provider

from astrbot_plugin_qzone.core.api.response import ApiResponse
from astrbot_plugin_qzone.core.llm_action import LLMAction
from astrbot_plugin_qzone.core.model import Comment, Post
from astrbot_plugin_qzone.core.self_comments import SelfCommentMemory
from astrbot_plugin_qzone.core import service as service_module
from astrbot_plugin_qzone.core.service import QzoneService
from astrbot_plugin_qzone.main import QzonePlugin

TZ = ZoneInfo("Asia/Shanghai")
UMO = "aiocqhttp:group:1"


def make_config(tmp_path):
    return SimpleNamespace(
        data_dir=tmp_path,
        timezone=TZ,
        connection=SimpleNamespace(backend="onebot"),
        comment=SimpleNamespace(
            like_when_comment=False,
            comment_provider_id="",
            comment_prompt="请评论这条说说",
            reply_provider_id="",
            reply_prompt="请回复这条评论",
        ),
        context=SimpleNamespace(),
        now=lambda: datetime(2026, 12, 30, 21, 0, tzinfo=TZ),
        now_str=lambda: "2026年12月30日 21:00:00",
    )


class FakeBackend:
    def __init__(self):
        self.comments = []
        self.replies = []

    async def close(self):
        pass

    async def get_uin(self):
        return 1001

    async def get_nickname(self):
        return "机器人"

    async def comment(self, post, content):
        self.comments.append((post.reference, content))
        return ApiResponse(ok=True, code=0, message=None, data={"tid": "c-new"}, raw={})

    async def reply(self, post, comment, content, **kwargs):
        self.replies.append((post.reference, comment.tid, content, kwargs))
        return ApiResponse(
            ok=True, code=0, message=None, data={"data": {"tid": "r-new"}}, raw={}
        )

    async def like(self, post):
        return ApiResponse(ok=True, code=0, message=None, data={}, raw={})


class FakeLLM:
    def __init__(self):
        self.previous = []

    async def generate_comment(self, post, *, umo=None, previous_comments=None):
        self.previous.append(list(previous_comments or []))
        return f"AI评论{len(self.previous)}"


class FakeProvider(Provider):
    def __init__(self):
        super().__init__({"type": "fake"}, {})
        self.calls = []

    def get_current_key(self):
        return "key"

    def set_key(self, key):
        pass

    async def get_models(self):
        return []

    async def text_chat(self, **kwargs):
        self.calls.append(kwargs)
        return LLMResponse(role="assistant", completion_text="第一次评论。")


def test_memory_round_trip_and_context(tmp_path):
    cfg = make_config(tmp_path)
    memory = SelfCommentMemory(cfg)
    post = Post(uin=2002, tid="post1", name="小明", text="期末周  好累\n但是快放假了")
    comment = Comment(
        uin=1001,
        nickname="机器人",
        content="抱抱你，假期马上就到啦",
        create_time=1798722000,
        tid="c1",
    )

    memory.record(post, comment, umo=UMO)

    reloaded = SelfCommentMemory(cfg)
    records = reloaded.for_post("2002:post1", 1001)
    assert len(records) == 1
    assert records[0].post_author == "小明"
    assert records[0].post_excerpt == "期末周 好累 但是快放假了"
    assert reloaded.has_commented("2002:post1", 1001)
    assert not reloaded.has_commented("2002:post1", 9999)

    block = reloaded.context_block()
    assert "# 你在 QQ 空间的近期评论" in block
    assert "2002:post1" in block
    assert "抱抱你，假期马上就到啦" in block


def test_memory_tolerates_corrupt_file_and_bad_entries(tmp_path):
    cfg = make_config(tmp_path)
    path = tmp_path / "self_comments.json"
    path.write_text("{broken", encoding="utf-8")
    assert SelfCommentMemory(cfg).context_block() == ""

    path.write_text(
        '[{"content": "有效评论", "post_ref": "1:2"}, {"content": ""}]',
        encoding="utf-8",
    )
    memory = SelfCommentMemory(cfg)
    assert [record.content for record in memory.recent()] == ["有效评论"]


@pytest.mark.asyncio
async def test_comment_post_persists_and_reuses_previous_comments(tmp_path, monkeypatch):
    backend = FakeBackend()
    monkeypatch.setattr(service_module, "create_qzone_backend", lambda cfg: backend)
    cfg = make_config(tmp_path)
    memory = SelfCommentMemory(cfg)
    llm = FakeLLM()
    service = QzoneService(cfg, llm, memory)

    post = Post(uin=2002, tid="post1", name="小明", text="期末周好累")
    result = await service.comment_post(post, umo=UMO, like=False)

    assert result is not None
    comment, liked = result
    assert comment.content == "AI评论1"
    assert not liked
    assert backend.comments == [("2002:post1", "AI评论1")]
    assert llm.previous == [[]]
    records = memory.for_post("2002:post1", 1001)
    assert [(record.content, record.umo) for record in records] == [
        ("AI评论1", UMO)
    ]

    # Reload the record from disk, as after a plugin restart.
    reloaded = SelfCommentMemory(cfg)
    post_again = Post(uin=2002, tid="post1", name="小明", text="期末周好累")
    await service.comment_post(post_again, umo=UMO, like=False)

    assert llm.previous[-1] == ["AI评论1"]
    assert "AI评论1" in reloaded.context_block()

    # Automatic comment flows skip posts remembered from earlier runs.
    fresh = QzoneService(cfg, FakeLLM(), SelfCommentMemory(cfg))
    filtered = await fresh._filter_not_commented(
        [Post(uin=2002, tid="post1", name="小明")], with_detail=True
    )
    assert filtered == []


@pytest.mark.asyncio
async def test_generate_comment_includes_previous_comments_in_prompt(tmp_path):
    cfg = make_config(tmp_path)
    provider = FakeProvider()
    llm = LLMAction(cfg)
    llm._get_provider = lambda *_: provider
    post = Post(uin=2002, tid="post1", name="小明", text="今天去看海了")

    result = await llm.generate_comment(post, previous_comments=["好羡慕", "记得防晒"])

    assert result == "第一次评论"
    prompt = provider.calls[0]["prompt"]
    assert "[你此前已在该说说下发表过的评论]" in prompt
    assert "- 好羡慕\n- 记得防晒" in prompt
    assert "请勿重复" in prompt


@pytest.mark.asyncio
async def test_reply_comment_is_remembered(tmp_path, monkeypatch):
    backend = FakeBackend()
    monkeypatch.setattr(service_module, "create_qzone_backend", lambda cfg: backend)
    cfg = make_config(tmp_path)
    memory = SelfCommentMemory(cfg)
    service = QzoneService(cfg, FakeLLM(), memory)
    target = Comment(
        uin=3003, nickname="路人", content="好羡慕", create_time=1, tid="c1"
    )
    post = Post(uin=2002, tid="post2", name="小红", text="去看海", comments=[target])

    reply = await service.reply_to_comment(post, target, content="下次一起", umo=UMO)

    assert reply.tid == "r-new"
    records = memory.for_post("2002:post2", 1001)
    assert [(record.kind, record.content) for record in records] == [
        ("reply", "下次一起")
    ]
    assert "回复了" in memory.context_block()


@pytest.mark.asyncio
async def test_llm_request_hook_appends_recent_comments(tmp_path):
    cfg = make_config(tmp_path)
    memory = SelfCommentMemory(cfg)
    memory.record(
        Post(uin=2002, tid="post1", name="小明", text="期末周好累"),
        Comment(uin=1001, nickname="机器人", content="AI评论", create_time=1798722000),
        umo=UMO,
    )
    plugin = SimpleNamespace(service=SimpleNamespace(memory=memory))
    req = SimpleNamespace(system_prompt="基础人格提示")
    event = object.__new__(AiocqhttpMessageEvent)

    await QzonePlugin.inject_comment_memory(plugin, event, req)

    assert req.system_prompt.startswith("基础人格提示")
    assert "# 你在 QQ 空间的近期评论" in req.system_prompt
    assert "AI评论" in req.system_prompt

    # Other platform events must not receive QQ Space comments.
    other_req = SimpleNamespace(system_prompt="原提示")
    await QzonePlugin.inject_comment_memory(
        plugin, SimpleNamespace(), other_req
    )
    assert other_req.system_prompt == "原提示"

    empty_plugin = SimpleNamespace(
        service=SimpleNamespace(memory=SelfCommentMemory(make_config(tmp_path / "empty")))
    )
    empty_req = SimpleNamespace(system_prompt="原提示")
    await QzonePlugin.inject_comment_memory(empty_plugin, event, empty_req)
    assert empty_req.system_prompt == "原提示"
