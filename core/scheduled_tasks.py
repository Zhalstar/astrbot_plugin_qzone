import asyncio

from astrbot.api import logger
from astrbot.core.cron import CronJobManager

from .config import PluginConfig
from .sender import Sender
from .service import QzoneService


class ScheduledTasks:
    """Manage QQ Space tasks registered with AstrBot's scheduler."""

    def __init__(
        self,
        cron: CronJobManager,
        cfg: PluginConfig,
        service: QzoneService,
        sender: Sender,
    ):
        self.cron = cron
        self.cfg = cfg
        self.service = service
        self.sender = sender
        self._job_ids: set[str] = set()
        self._lock = asyncio.Lock()

    async def start(self) -> None:
        """Register configured jobs and remove leftover rows from previous runs."""
        async with self._lock:
            if self._job_ids:
                return

            tasks = (
                ("QQ空间定时发说说", self.cfg.publish.publish_cron, self._publish),
                ("QQ空间定时评论", self.cfg.comment.comment_cron, self._comment),
            )
            task_names = {name for name, _, _ in tasks}
            # Non-persistent jobs still have rows in AstrBot's task list after a crash.
            for job in await self.cron.list_jobs("basic"):
                if job.name in task_names and not job.persistent:
                    await self.cron.delete_job(job.job_id)

            for name, expression, handler in tasks:
                if not expression or not expression.strip():
                    continue
                job = None
                try:
                    # Keep the ID before validation so a failed enable can be undone.
                    job = await self.cron.add_basic_job(
                        name=name,
                        cron_expression=expression,
                        handler=handler,
                        timezone=self.cfg.timezone.key,
                        enabled=False,
                        persistent=False,
                    )
                    self._job_ids.add(job.job_id)
                    if await self.cron.update_job(job.job_id, enabled=True) is None:
                        self._job_ids.discard(job.job_id)
                except (Exception, asyncio.CancelledError) as exc:
                    if job is not None:
                        try:
                            await self.cron.delete_job(job.job_id)
                        except Exception:
                            logger.exception(
                                "Could not clean up QQ Space cron job %s", job.job_id
                            )
                        else:
                            self._job_ids.discard(job.job_id)
                    if isinstance(exc, asyncio.CancelledError):
                        raise
                    logger.exception("Could not register QQ Space cron job %s", name)

    async def stop(self) -> None:
        """Remove registered jobs and cancel their active runs."""
        async with self._lock:
            for job_id in self._job_ids.copy():
                try:
                    await self.cron.delete_job(job_id)
                except Exception:
                    logger.exception("Could not remove QQ Space cron job %s", job_id)
                else:
                    self._job_ids.remove(job_id)

    async def _publish(self) -> None:
        """Generate and publish a scheduled QQ Space post."""
        post = await self.service.generate_and_publish()
        await self.sender.send_admin_post(post, message="定时发说说")

    async def _comment(self) -> None:
        """Comment on recent posts the bot has yet to comment on."""
        posts = await self.service.query_feeds(num=20, no_self=True, no_commented=True)
        for post in posts:
            try:
                if not await self.service.comment_post(post, once=True):
                    continue
                await self.sender.send_admin_post(post, message="定时读说说")
            except Exception:
                logger.exception(
                    "Could not comment on QQ Space post %s", post.reference
                )
