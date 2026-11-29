from pathlib import Path

from aiocqhttp import CQHttp

from .model import Post
from .renderer import QzoneCardRenderer
from .service import QzoneService


class QzoneApi:
    """Expose QQ Space operations to dependent AstrBot plugins."""

    version = 1

    def __init__(self, service: QzoneService, renderer: QzoneCardRenderer):
        self._service = service
        self._renderer = renderer

    async def publish(
        self, *, text: str, images: list[str], client: CQHttp
    ) -> str | None:
        """Publish content through the configured QQ Space account.

        Args:
            text: Text of the published post.
            images: Images to upload with the post.
            client: OneBot client to use when QQ Space has no client yet.

        Returns:
            The remote post ID when QQ Space supplies one.

        Raises:
            RuntimeError: If QQ Space rejects the publication.
        """
        self._service.bind_client(client)
        return (await self._service.publish_post(text=text, images=images)).tid

    async def render_card(
        self, *, text: str, images: list[str], name: str, uin: int, create_time: int
    ) -> Path | None:
        """Render a QQ Space card for display in a dependent plugin.

        Args:
            text: Text shown on the card.
            images: Image URLs shown on the card.
            name: Display name shown on the card.
            uin: QQ number used to fetch an avatar, or zero to omit the avatar.
            create_time: Content timestamp in Unix seconds.

        Returns:
            Path to the rendered image, if available.
        """
        return await self._renderer.render_post(
            Post(text=text, images=images, name=name, uin=uin, create_time=create_time)
        )
