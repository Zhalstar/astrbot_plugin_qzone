import base64

from astrbot.api import logger
from astrbot.api.star import Context
from astrbot.api.web import json_response, request

from .model import Post
from .service import QzoneService


class WebController:
    """Register and handle the QQ Space plugin dashboard APIs."""

    def __init__(self, context: Context, service: QzoneService):
        """Register dashboard routes using the plugin's shared QQ Space session.

        Args:
            context: AstrBot context used to register routes.
            service: QQ Space operations shared with chat commands.
        """
        self.context = context
        self.service = service
        self._page_post_refs: dict[str, Post] = {}
        self._register_page_web_apis()

    def _register_page_web_apis(self) -> None:
        routes = (
            ("page/status", self.page_status, ["GET"], "Qzone dashboard status"),
            ("page/feed", self.page_feed, ["GET"], "Qzone dashboard feed"),
            ("page/detail", self.page_detail, ["GET"], "Qzone dashboard detail"),
            ("page/publish", self.page_publish, ["POST"], "Qzone dashboard publish"),
            ("page/like", self.page_like, ["POST"], "Qzone dashboard like"),
            ("page/comment", self.page_comment, ["POST"], "Qzone dashboard comment"),
            ("page/reply", self.page_reply, ["POST"], "Qzone dashboard reply"),
            ("page/delete", self.page_delete, ["POST"], "Qzone dashboard delete"),
            (
                "page/upload-media",
                self.page_upload_media,
                ["POST"],
                "Qzone dashboard upload media",
            ),
        )
        for endpoint, handler, methods, desc in routes:
            self.context.register_web_api(
                f"/astrbot_plugin_qzone/{endpoint}",
                handler,
                methods,
                desc,
            )

    async def _page_json(self, callback):
        try:
            payload = await callback()
            status = 200
        except Exception as exc:
            logger.exception("qzone page api failed: %s", exc)
            message = str(exc) or "请求失败"
            payload = {
                "ok": False,
                # The dashboard bridge needs a top-level string for error messages.
                "message": message,
                "error": {"message": message},
            }
            status = 400
        return json_response(payload, status_code=status)

    async def _page_json_body(self) -> dict:
        data = await request.json()
        return data if isinstance(data, dict) else {}

    async def _build_page_status(self) -> dict:
        try:
            uin, nickname = await self.service.get_account()
            bound = True
        except Exception:
            uin = 0
            nickname = ""
            bound = False
        return {
            "ok": True,
            "data": {
                "daemon": {"state": "ready" if bound else "offline"},
                "login": {
                    "bound": bound,
                    "uin": uin,
                    "nickname": nickname,
                    "avatar": "",
                },
                "limits": {
                    "feed": 10,
                    "images": 9,
                },
            },
        }

    def _remember_page_post(self, post: Post) -> str:
        post_id = f"{post.uin}:{post.tid}"
        self._page_post_refs[post_id] = post
        return post_id

    def _page_post_payload(
        self,
        post: Post,
        *,
        include_comments: bool = False,
        self_uin: int = 0,
    ) -> dict:
        images = list(dict.fromkeys([*(post.images or []), *(post.videos or [])]))
        payload = {
            "id": self._remember_page_post(post),
            "author": {
                "uin": post.uin,
                "nickname": post.name or str(post.uin),
                "avatar": post.avatar_url or "",
            },
            "content": post.text or post.rt_con or "",
            "created_at": int(post.create_time or 0),
            "stats": {
                "likes": 0,
                "comments": len(post.comments or []),
            },
            "liked": False,
            "images": images,
            "can_delete": bool(self_uin and int(post.uin) == int(self_uin)),
        }
        if include_comments:
            payload["comments"] = [
                {
                    "id": str(comment.tid)
                    if comment.tid is not None
                    else f"local-{index}",
                    "author": {
                        "uin": comment.uin,
                        "nickname": comment.nickname or str(comment.uin),
                    },
                    "content": comment.content,
                    "created_at": int(comment.create_time or 0),
                    "can_reply": comment.tid is not None and bool(comment.uin),
                    "parent_id": str(comment.parent_tid)
                    if comment.parent_tid is not None
                    else None,
                }
                for index, comment in enumerate(post.comments or [], start=1)
            ]
        return payload

    def _require_page_post(self, post_id: str) -> Post:
        post = self._page_post_refs.get(str(post_id or "").strip())
        if not post:
            raise RuntimeError("说说引用已失效，请刷新页面后重试")
        return post

    async def page_status(self):
        return await self._page_json(self._build_page_status)

    async def page_feed(self):
        async def handler():
            params = request.query
            scope = str(params.get("scope") or "friends")
            self_uin = await self.service.get_uin()
            target_id = None
            if scope == "self":
                target_id = str(self_uin)
            elif scope == "profile":
                target_id = str(params.get("hostuin") or "").strip() or None
            posts = await self.service.query_feeds(
                target_id=target_id,
                pos=0,
                num=min(max(int(params.get("limit") or 10), 1), 10),
                with_detail=False,
            )
            return {
                "ok": True,
                "data": {
                    "items": [
                        self._page_post_payload(post, self_uin=self_uin)
                        for post in posts
                    ],
                    "cursor": "",
                    "has_more": False,
                },
            }

        return await self._page_json(handler)

    async def page_detail(self):
        async def handler():
            params = request.query
            post = self._require_page_post(params.get("id", ""))
            matched = await self.service.get_post_detail(post)
            return {
                "ok": True,
                "data": {
                    "post": self._page_post_payload(
                        matched,
                        include_comments=True,
                        self_uin=await self.service.get_uin(),
                    )
                },
            }

        return await self._page_json(handler)

    async def page_publish(self):
        async def handler():
            body = await self._page_json_body()
            media = body.get("media") or []
            images = []
            for item in media:
                if not isinstance(item, dict):
                    continue
                source = str(item.get("source") or "")
                if source.startswith("base64://"):
                    images.append(base64.b64decode(source.removeprefix("base64://")))
            post = await self.service.publish_post(
                text=str(body.get("content") or ""),
                images=images,
            )
            return {
                "ok": True,
                "data": {"post": self._page_post_payload(post)},
                "message": "说说已发布。",
            }

        return await self._page_json(handler)

    async def page_like(self):
        async def handler():
            body = await self._page_json_body()
            post = self._require_page_post(body.get("id", ""))
            await self.service.like_post(post)
            return {"ok": True, "data": {"liked": True, "verified": True}}

        return await self._page_json(handler)

    async def page_comment(self):
        async def handler():
            body = await self._page_json_body()
            post = self._require_page_post(body.get("id", ""))
            content = str(body.get("content") or "").strip()
            result = await self.service.comment_post(post, content=content)
            if result is None:
                raise RuntimeError("该说说已有评论正在发送")
            comment, _ = result
            payload = {
                "id": str(comment.tid)
                if comment.tid is not None
                else f"local-{len(post.comments)}",
                "content": comment.content,
                "author": {
                    "uin": comment.uin,
                    "nickname": comment.nickname,
                    "avatar": "",
                },
            }
            return {"ok": True, "data": {"comment": payload}, "message": "评论已发送。"}

        return await self._page_json(handler)

    async def page_reply(self):
        async def handler():
            body = await self._page_json_body()
            post = self._require_page_post(body.get("id", ""))
            content = str(body.get("content") or "").strip()
            if not content:
                raise ValueError("回复内容不能为空")
            comment_id = str(body.get("commentid", ""))
            author_id = str(body.get("comment_uin") or body.get("commentuin") or "")
            comment = next(
                (
                    item
                    for item in post.comments
                    if item.tid is not None
                    and str(item.tid) == comment_id
                    and (not author_id or str(item.uin) == author_id)
                ),
                None,
            )
            if comment is None:
                raise ValueError("未找到要回复的评论")
            reply = await self.service.reply_to_comment(
                post,
                comment,
                content=content,
            )
            payload = {
                "id": str(reply.tid) if reply.tid is not None else "",
                "content": reply.content,
                "author": {"uin": reply.uin, "nickname": reply.nickname, "avatar": ""},
            }
            return {"ok": True, "data": {"reply": payload}, "message": "回复已发送。"}

        return await self._page_json(handler)

    async def page_delete(self):
        async def handler():
            body = await self._page_json_body()
            post = self._require_page_post(body.get("id", ""))
            await self.service.delete_post(post)
            return {"ok": True, "data": {}, "message": "说说已删除。"}

        return await self._page_json(handler)

    async def page_upload_media(self):
        async def handler():
            files = await request.files()
            upload = files.get("file") or files.get("image") or files.get("media")
            if upload is None:
                raise RuntimeError("没有收到图片文件")
            data = await upload.read()
            return {
                "ok": True,
                "data": {
                    "media": {
                        "kind": "image",
                        "name": upload.filename or "image.jpg",
                        "source": f"base64://{base64.b64encode(data).decode('ascii')}",
                        "size": len(data),
                        "mime_type": getattr(upload, "content_type", "")
                        or "image/jpeg",
                    }
                },
            }

        return await self._page_json(handler)
