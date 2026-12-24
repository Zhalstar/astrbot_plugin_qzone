import asyncio
import json
import random
from pathlib import Path
from urllib.parse import urlsplit

from astrbot.api import logger
from astrbot.api.event import filter
from astrbot.api.star import Context, Star
from astrbot.core import AstrBotConfig
from astrbot.core.platform.sources.aiocqhttp.aiocqhttp_message_event import (
    AiocqhttpMessageEvent,
)
from astrbot.core.utils.astrbot_path import (
    get_astrbot_system_tmp_path,
    get_astrbot_temp_path,
)

from .core.config import PluginConfig
from .core.llm_action import LLMAction
from .core.model import Post
from .core.post_selections import PostSelections
from .core.public_api import QzoneApi
from .core.scheduled_tasks import ScheduledTasks
from .core.sender import Sender
from .core.service import QzoneService
from .core.utils import get_ats, get_image_urls, parse_range
from .core.web_controller import WebController

_FEED_LOOKAHEAD = 3


class QzonePlugin(Star):
    def __init__(self, context: Context, config: AstrBotConfig):
        super().__init__(context)
        self.context = context
        self.cfg = PluginConfig(config, context)
        self.sender = Sender(self.cfg)
        self.service = QzoneService(self.cfg, LLMAction(self.cfg))
        self.selections = PostSelections()
        self.qzone_api = QzoneApi(self.service, self.sender.renderer)
        self.scheduled_tasks = ScheduledTasks(
            context.cron_manager, self.cfg, self.service, self.sender
        )
        self.web_controller = WebController(context, self.service)
        self._prob_reading_users: set[str] = set()
        self._bg_tasks: set[asyncio.Task[None]] = set()
        self._closing: bool = False

    async def initialize(self) -> None:
        """Register configured QQ Space tasks with AstrBot's scheduler."""
        await self.scheduled_tasks.start()

    async def terminate(self) -> None:
        """Cancel scheduled tasks before closing the QQ Space client."""
        self._closing = True
        while self._bg_tasks:
            bg_tasks = list(self._bg_tasks)
            for task in bg_tasks:
                task.cancel()
            await asyncio.gather(*bg_tasks, return_exceptions=True)
        self._prob_reading_users.clear()
        try:
            await self.scheduled_tasks.stop()
        finally:
            await self.service.close()

    async def _get_posts(
        self,
        event: AiocqhttpMessageEvent,
        *,
        with_detail: bool = False,
        no_commented: bool = False,
        no_self: bool = False,
        default_count: int = 1,
    ) -> list[Post]:
        try:
            at_ids = get_ats(event)
            target_id = at_ids[0] if at_ids else None
            if target_id is not None and not target_id.isdecimal():
                raise ValueError("请指定一位群友")
            pos, num = parse_range(
                event, has_target=target_id is not None, default_count=default_count
            )
            logger.debug(
                "Querying QQ Space posts: %s",
                (target_id, pos, num, with_detail, no_commented, no_self),
            )
            posts = await self.service.query_feeds(
                target_id=target_id,
                pos=pos,
                num=num,
                with_detail=with_detail,
                no_commented=no_commented,
                no_self=no_self,
                lookahead=_FEED_LOOKAHEAD,
            )
        except Exception as exc:
            if not isinstance(exc, ValueError):
                logger.exception("Could not query QQ Space posts")
            await event.send(event.plain_result(str(exc)))
            event.stop_event()
            return []
        if not posts:
            await event.send(
                event.plain_result(
                    f"所选位置及其后 {_FEED_LOOKAHEAD} 个位置没有可用说说"
                )
            )
            event.stop_event()
        return posts

    @filter.platform_adapter_type(filter.PlatformAdapterType.AIOCQHTTP)
    async def prob_read_feed(self, event: AiocqhttpMessageEvent):
        """监听消息"""
        if self._closing or not isinstance(event, AiocqhttpMessageEvent):
            return
        self.service.bind_client(event.bot)
        if event.is_private_chat() and not self.cfg.comment.allow_private:
            return
        if len(self._bg_tasks) >= 5:
            return
        sender_id = event.get_sender_id()
        if (
            self.cfg.comment.is_ignore_user(sender_id)
            or random.random() >= self.cfg.comment.read_prob
        ):
            return
        if sender_id in self._prob_reading_users:
            return
        self._prob_reading_users.add(sender_id)
        umo = event.unified_msg_origin
        bot = event.bot
        task = asyncio.create_task(self._run_prob_read_feed(sender_id, umo, bot))
        self._bg_tasks.add(task)
        task.add_done_callback(self._bg_tasks.discard)
        return

    async def _run_prob_read_feed(self, sender_id: str, umo: str, bot) -> None:
        try:
            posts = await self.service.query_feeds(
                target_id=sender_id, no_self=True, no_commented=True
            )
            for post in posts:
                result = await self.service.comment_post(
                    post, umo=umo, once=True
                )
                if result is None:
                    continue
                match self.cfg.display.comment_notification:
                    case "当前会话":
                        await self.sender.send_post_by_umo(
                            umo, post, message="触发读说说"
                        )
                    case "Bot管理员":
                        await self.sender.send_admin_post(
                            post,
                            client=bot,
                            message="触发读说说",
                            use_manage_group=False,
                        )
        except asyncio.CancelledError:
            raise
        except Exception as e:
            _err = str(e)
            if "无权限查看" in _err or "无权限访问动态流" in _err:
                logger.debug(f"Skip unviewable qzone: {_err}")
            else:
                logger.exception("Could not comment on a post triggered by a message")
        finally:
            self._prob_reading_users.discard(sender_id)

    @filter.permission_type(filter.PermissionType.ADMIN)
    @filter.command("查看访客")
    async def view_visitor(self, event: AiocqhttpMessageEvent):
        """查看访客"""
        try:
            msg = await self.service.view_visitor()
            await self.sender.send_msg(event, msg)
        except Exception as e:
            yield event.plain_result(str(e))
            logger.error(e)

    @filter.command("看说说", alias={"查看说说"})
    async def view_feed(self, event: AiocqhttpMessageEvent):
        """看说说 [@群友] [序号/范围]。"""
        posts = await self._get_posts(
            event, with_detail=True, default_count=self.cfg.display.view_count
        )
        if not posts:
            return
        await self.sender.send_posts(event, posts)
        self.selections.remember(event, posts)

    @filter.command("赞说说")
    async def like_feed(self, event: AiocqhttpMessageEvent):
        """赞说说 [@群友] [序号/范围]。"""
        posts = await self._get_posts(event)
        for post in posts:
            try:
                await self.service.like_post(post)
                await self.sender.send_post(event, post, message="已点赞")
            except Exception as e:
                await event.send(event.plain_result(str(e)))
                logger.error(e)

    @filter.command("评说说", alias={"评论说说", "读说说"})
    async def comment_feed(self, event: AiocqhttpMessageEvent):
        """评说说 [@群友] [序号/范围]。"""
        posts = await self._get_posts(event, no_commented=True, no_self=True)
        for post in posts:
            try:
                result = await self.service.comment_post(
                    post, umo=event.unified_msg_origin, once=True
                )
                if result is None:
                    await event.send(event.plain_result("这条说说已评论或正在评论"))
                    continue
                _, liked = result
                msg = "已评论并点赞" if liked else "已评论"
                await self.sender.send_post(event, post, message=msg)
            except Exception as e:
                await event.send(event.plain_result(str(e)))
                logger.error(e)

    @filter.permission_type(filter.PermissionType.ADMIN)
    @filter.command("发说说")
    async def publish_feed(self, event: AiocqhttpMessageEvent):
        """发说说 <内容> <图片>, 由用户指定内容"""
        text = event.message_str.partition(" ")[2]
        images = await get_image_urls(event)
        try:
            post = await self.service.publish_post(text=text, images=images)
            self.selections.remember(event, [post])
            await self.sender.send_post(event, post, message="已发布")
            event.stop_event()
        except Exception as e:
            yield event.plain_result(str(e))
            logger.error(e)

    @filter.permission_type(filter.PermissionType.ADMIN)
    @filter.command("删说说")
    async def delete_feed(self, event: AiocqhttpMessageEvent):
        """删说说 <短编号>，删除机器人发布的说说。"""
        args = event.message_str.split(maxsplit=1)
        try:
            if get_ats(event):
                raise ValueError("请使用「删说说 编号」，编号来自最近一次查看或发布")
            post = self.selections.resolve(
                event, args[1].strip() if len(args) > 1 else ""
            )
            await self.service.delete_post(post)
        except (ValueError, RuntimeError) as exc:
            yield event.plain_result(str(exc))
            return
        except Exception:
            logger.exception("Could not delete a QQ Space post")
            yield event.plain_result("删除说说失败")
            return
        self.selections.discard(post)
        yield event.plain_result("已删除说说")

    @filter.command("回评", alias={"回复评论"})
    async def reply_comment(
        self,
        event: AiocqhttpMessageEvent,
        selection: str = "1",
        comment_index: int = -1,
    ):
        """回评 [短编号] [评论索引]，默认选择第 1 条说说的最后一条可回复评论。"""
        try:
            post = self.selections.resolve(event, selection)
            uin = await self.service.get_uin()
            post = await self.service.get_post_detail(post)
            comments = [comment for comment in post.comments if comment.uin != uin]
            if not comments:
                yield event.plain_result("没有可回复的评论")
                return
            if not -len(comments) <= comment_index < len(comments):
                yield event.plain_result(
                    f"索引越界, 当前仅有 {len(comments)} 条可回复评论"
                )
                return
            await self.service.reply_to_comment(
                post,
                comments[comment_index],
                umo=event.unified_msg_origin,
            )
        except Exception as exc:
            logger.exception("Could not reply to a QQ Space comment")
            yield event.plain_result(str(exc))
            return

        await self.sender.send_post(event, post, message="已回复评论")

    @filter.llm_tool()
    async def llm_view_feed(
        self,
        event: AiocqhttpMessageEvent,
        user_id: str | None = None,
        pos: int | None = None,
        like: bool = False,
        selection: int | None = None,
        num: int | None = None,
    ) -> str:
        """查看 QQ 空间说说，并返回可用于后续操作的短编号。

        Args:
            user_id (string): 目标 QQ 号。省略时查询动态流。
            pos (number): 从 0 开始的查询起点，0 表示最新一条。只指定 pos 时查看一条。
            like (boolean): 是否点赞。仅可对通过 selection 或单条查询明确选定的说说点赞。
            selection (number): 可选。当前用户在本会话最近查看或发布的说说短编号，从 1 开始。指定时直接定位该条说说。
            num (number): 从 pos 起查询的条数。省略 pos 和 num 时使用插件配置的默认条数。

        Returns:
            JSON 字符串，包含操作结果和 posts 数组，每项含短编号、作者、正文和图片。
        """
        result: dict[str, object] = {"ok": False, "liked": False}
        try:
            if selection is not None:
                posts = [
                    await self.service.get_post_detail(
                        self.selections.resolve(event, selection)
                    )
                ]
                first_number = int(selection)
            else:
                target_id = (user_id or "").strip() or None
                if target_id and (
                    not target_id.isascii()
                    or not target_id.isdecimal()
                    or not int(target_id)
                ):
                    raise ValueError("请提供有效的目标 QQ 号")
                explicit_query = pos is not None or num is not None
                if num is None:
                    num = self.cfg.display.view_count if pos is None else 1
                if isinstance(num, float) and num.is_integer():
                    num = int(num)
                if type(num) is not int or num < 1:
                    raise ValueError("说说查询条数必须是正整数")
                if like and (not explicit_query or num != 1):
                    raise ValueError("请先查看说说，再指定一条说说的短编号点赞")
                if pos is None:
                    pos = 0
                if isinstance(pos, float) and pos.is_integer():
                    pos = int(pos)
                if type(pos) is not int or pos < 0:
                    raise ValueError("说说索引必须是大于或等于 0 的整数")
                posts = await self.service.query_feeds(
                    target_id=target_id,
                    pos=pos,
                    num=num,
                    with_detail=True,
                    lookahead=0 if like else _FEED_LOOKAHEAD,
                )
                if not posts:
                    raise ValueError("查询结果为空")
                first_number = 1
            if like:
                await self.service.like_post(posts[0])
                result["liked"] = True
        except (ValueError, RuntimeError) as exc:
            result["error"] = str(exc) or "QQ 空间操作失败"
            return json.dumps(result, ensure_ascii=False)
        except Exception:
            logger.exception("QQ Space feed tool failed")
            result["error"] = "QQ 空间操作失败"
            return json.dumps(result, ensure_ascii=False)

        result["ok"] = True
        result["posts"] = [
            {
                "selection": number if post.reference else None,
                "author": post.show_name or str(post.uin),
                "text": post.text,
                "repost_text": post.rt_con,
                "images": post.images,
            }
            for number, post in enumerate(posts, first_number)
        ]
        try:
            if like:
                await self.sender.send_post(event, posts[0], message="已点赞")
            else:
                await self.sender.send_posts(event, posts)
        except Exception:
            logger.exception("Could not send the QQ Space post card")
            result["card_sent"] = False
        if selection is None:
            self.selections.remember(event, posts)
        return json.dumps(result, ensure_ascii=False)

    @filter.llm_tool()
    async def llm_comment_feed(
        self, event: AiocqhttpMessageEvent, selection: int, comment_text: str = ""
    ) -> str:
        """在指定 QQ 空间说说下发表一级评论。

        Args:
            selection (number): 当前用户在本会话最近查看或发布的说说短编号，从 1 开始。可先用 llm_view_feed 查找。
            comment_text (string): 评论正文。留空时由插件根据说说内容生成。

        Returns:
            JSON 字符串，包含操作状态及成功发送的评论。
        """
        try:
            post = await self.service.get_post_detail(
                self.selections.resolve(event, selection)
            )
            comment_result = await self.service.comment_post(
                post,
                content=comment_text.strip() or None,
                umo=event.unified_msg_origin,
                like=False,
            )
            if comment_result is None:
                raise RuntimeError("该说说已有评论正在发送")
        except (ValueError, RuntimeError) as exc:
            return json.dumps(
                {"ok": False, "error": str(exc) or "评论说说失败"}, ensure_ascii=False
            )
        except Exception:
            logger.exception("QQ Space commenting tool failed")
            return json.dumps(
                {"ok": False, "error": "评论说说失败"}, ensure_ascii=False
            )

        comment, _ = comment_result
        result: dict[str, object] = {
            "ok": True,
            "selection": int(selection),
            "comment": {"text": comment.content},
        }
        try:
            await self.sender.send_post(event, post, message="已评论")
        except Exception:
            logger.exception("Could not send the commented QQ Space post card")
            result["card_sent"] = False
        return json.dumps(result, ensure_ascii=False)

    @filter.llm_tool()
    async def llm_delete_feed(
        self, event: AiocqhttpMessageEvent, selection: int
    ) -> str:
        """删除机器人发布的一条 QQ 空间说说。

        Args:
            selection (number): 当前用户在本会话最近查看或发布的说说短编号，从 1 开始。刚发布的说说使用发布工具返回的编号。

        Returns:
            JSON 字符串，包含删除状态和已删除的说说短编号。
        """
        if not event.is_admin():
            return json.dumps(
                {"ok": False, "error": "仅管理员可删说说"}, ensure_ascii=False
            )

        try:
            post = self.selections.resolve(event, selection)
            await self.service.delete_post(post)
        except (ValueError, RuntimeError) as exc:
            return json.dumps(
                {"ok": False, "error": str(exc) or "删除说说失败"}, ensure_ascii=False
            )
        except Exception:
            logger.exception("QQ Space deletion tool failed")
            return json.dumps(
                {"ok": False, "error": "删除说说失败"}, ensure_ascii=False
            )
        self.selections.discard(post)
        return json.dumps({"ok": True, "selection": int(selection)}, ensure_ascii=False)

    @filter.llm_tool()
    async def llm_publish_feed(
        self,
        event: AiocqhttpMessageEvent,
        text: str = "",
        get_image: bool = True,
        images: list[str] | None = None,
    ) -> str:
        """发布内容到 QQ 空间。

        Args:
            text (string): 发布正文。
            get_image (boolean): 省略 images 时，是否使用当前消息及其引用中的图片。默认 True。
            images (list[string]): 显式指定图片，支持 HTTP(S) URL 和 AstrBot 临时目录内的绝对路径，例如其他工具返回的图片路径。传空数组只发正文。

        Returns:
            JSON 字符串，包含发布状态和短编号 selection。获取到发布记录时为 1。
        """
        if not event.is_admin():
            return json.dumps(
                {"ok": False, "error": "仅管理员可发说说"}, ensure_ascii=False
            )

        try:
            if images is None:
                sources = await get_image_urls(event) if get_image else []
            else:
                if not isinstance(images, list):
                    raise ValueError("images 必须是图片地址数组")
                roots = (
                    Path(get_astrbot_temp_path()).resolve(),
                    Path(get_astrbot_system_tmp_path()).resolve(),
                )
                sources = []
                for index, image in enumerate(images, 1):
                    if not isinstance(image, str) or not (source := image.strip()):
                        raise ValueError(f"第 {index} 张图片缺少有效地址")
                    path = Path(source)
                    if path.is_absolute() and not path.drive.startswith("\\\\"):
                        path = path.resolve()
                        if not any(path.is_relative_to(root) for root in roots):
                            raise ValueError(
                                f"第 {index} 张图片必须位于 AstrBot 临时目录"
                            )
                        if not path.is_file():
                            raise ValueError(f"第 {index} 张图片文件不存在")
                        source = str(path)
                    else:
                        url = urlsplit(source)
                        if url.scheme not in ("http", "https") or not url.hostname:
                            raise ValueError(
                                f"第 {index} 张图片需要 URL 或临时文件绝对路径"
                            )
                    sources.append(source)
            if not text.strip() and not sources:
                raise ValueError("请提供说说正文或图片")
            post = await self.service.publish_post(text=text, images=sources)
        except (ValueError, RuntimeError) as exc:
            return json.dumps(
                {"ok": False, "error": str(exc) or "发布说说失败"},
                ensure_ascii=False,
            )
        except Exception:
            logger.exception("QQ Space publishing tool failed")
            return json.dumps(
                {"ok": False, "error": "发布说说失败"}, ensure_ascii=False
            )

        self.selections.remember(event, [post])
        result: dict[str, object] = {
            "ok": True,
            "selection": 1 if post.reference else None,
        }
        try:
            await self.sender.send_post(event, post, message="已发布")
        except Exception:
            logger.exception("Could not send the published QQ Space post card")
            result["card_sent"] = False
        return json.dumps(result, ensure_ascii=False)
