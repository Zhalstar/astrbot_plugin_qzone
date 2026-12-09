"""Regression tests for the AgentWakeupEvent guard in ``prob_read_feed``.

AstrBot dispatches ``AgentWakeupEvent`` for cron / background wakeups.  The
event carries the target session's platform metadata, so it passes
``@filter.platform_adapter_type(PlatformAdapterType.AIOCQHTTP)`` and reached
the qzone message listener.  ``AgentWakeupEvent`` is not an
``AiocqhttpMessageEvent`` and has no ``.bot`` attribute, so the listener
raised ``AttributeError: 'AgentWakeupEvent' object has no attribute 'bot'``
and AstrBot printed a plugin error in the chat on every wakeup.

These tests are self-contained: they load the plugin package from this
repository and only depend on ``astrbot`` (a plugin dependency) and pytest.
"""

from __future__ import annotations

import asyncio
import importlib.util
import sys
import types
from pathlib import Path
from types import SimpleNamespace

import pytest

from astrbot.core.message.components import Plain
from astrbot.core.platform.agent_wakeup_event import AgentWakeupEvent
from astrbot.core.platform.astrbot_message import AstrBotMessage, MessageMember
from astrbot.core.platform.message_session import MessageSession
from astrbot.core.platform.message_type import MessageType
from astrbot.core.platform.platform_metadata import PlatformMetadata
from astrbot.core.platform.sources.aiocqhttp.aiocqhttp_message_event import (
    AiocqhttpMessageEvent,
)
from astrbot.core.star.filter.platform_adapter_type import (
    PlatformAdapterType,
    PlatformAdapterTypeFilter,
)

REPO = Path(__file__).resolve().parents[1]
_PKG = "astrbot_plugin_qzone_under_test"


def _load_plugin_main():
    """Import the plugin's ``main.py`` as a package module."""
    if _PKG + ".main" in sys.modules:
        return sys.modules[_PKG + ".main"]

    package = types.ModuleType(_PKG)
    package.__path__ = [str(REPO)]
    sys.modules[_PKG] = package

    spec = importlib.util.spec_from_file_location(_PKG + ".main", REPO / "main.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[_PKG + ".main"] = module
    try:
        spec.loader.exec_module(module)
    except Exception:
        sys.modules.pop(_PKG + ".main", None)
        sys.modules.pop(_PKG, None)
        raise
    return module


def _platform_meta() -> PlatformMetadata:
    return PlatformMetadata(
        name="aiocqhttp", description="test adapter", id="aiocqhttp"
    )


def _wakeup_event() -> AgentWakeupEvent:
    """A cron wakeup for an aiocqhttp session, as AstrBot produces it."""
    session = MessageSession("aiocqhttp", MessageType.FRIEND_MESSAGE, "10001")
    return AgentWakeupEvent(
        context=SimpleNamespace(),
        session=session,
        platform_meta=_platform_meta(),
        prompt="wakeup from cron",
        source="cron",
    )


def _aiocqhttp_event(bot) -> AiocqhttpMessageEvent:
    """A real AiocqhttpMessageEvent carrying the given bot client."""
    message = AstrBotMessage()
    message.type = MessageType.FRIEND_MESSAGE
    message.self_id = "10000"
    message.session_id = "10001"
    message.message_id = "message-1"
    message.sender = MessageMember(user_id="10001", nickname="tester")
    message.message = [Plain("hi")]
    message.message_str = "hi"
    message.raw_message = "hi"
    return AiocqhttpMessageEvent(
        "hi", message, _platform_meta(), "10001", bot=bot
    )


def _plugin_stub(bound: list):
    """Minimal object providing the attributes prob_read_feed touches.

    ``is_ignore_user`` returns True, so the handler stops right after
    ``bind_client`` and no QQ Space request is made.
    """
    service = SimpleNamespace(bind_client=bound.append)
    cfg = SimpleNamespace(
        comment=SimpleNamespace(is_ignore_user=lambda uid: True, read_prob=0.0)
    )
    return SimpleNamespace(service=service, cfg=cfg, sender=SimpleNamespace())


def test_wakeup_event_passes_aiocqhttp_platform_filter():
    """The platform filter alone lets a wakeup event through."""
    event = _wakeup_event()
    assert event.get_platform_name() == "aiocqhttp"
    assert (
        PlatformAdapterTypeFilter(PlatformAdapterType.AIOCQHTTP).filter(event, None)
        is True
    )
    assert not hasattr(event, "bot")


def test_prob_read_feed_ignores_agent_wakeup_event():
    """The entry guard must skip wakeup events without touching service."""
    module = _load_plugin_main()
    bound: list = []
    asyncio.run(
        module.QzonePlugin.prob_read_feed(_plugin_stub(bound), _wakeup_event())
    )
    assert bound == []


def test_prob_read_feed_binds_client_for_real_aiocqhttp_event():
    """Real aiocqhttp messages keep the original behaviour."""
    module = _load_plugin_main()
    bound: list = []
    bot = SimpleNamespace()
    asyncio.run(
        module.QzonePlugin.prob_read_feed(
            _plugin_stub(bound), _aiocqhttp_event(bot)
        )
    )
    assert bound == [bot]
