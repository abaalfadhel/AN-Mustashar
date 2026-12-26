"""Optional, UNOFFICIAL TikTok LIVE reader (TikTokLive package). Read-only: it sends nothing."""
import asyncio


class TikTok:
    def __init__(self, store, engine):
        self.store, self.engine = store, engine
        self.task = None
        try:
            import TikTokLive  # noqa: F401
            self.state, self.detail = "Not Connected", ""
        except ImportError:
            self.state, self.detail = "Unsupported", "حزمة TikTokLive غير مثبتة على الخادم"

    def connect(self):
        if self.state == "Unsupported":
            return
        if not self.store.settings()["tiktok_username"]:
            self.state, self.detail = "Configuration Required", "أدخل اسم المستخدم"
            return
        if not self.task or self.task.done():
            self.task = asyncio.create_task(self._run())

    async def disconnect(self):
        if self.task:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
            self.task, self.state, self.detail = None, "Not Connected", ""

    def _client(self):
        from TikTokLive import TikTokLiveClient
        from TikTokLive.client.web.web_settings import WebDefaults
        from TikTokLive.events import CommentEvent, ConnectEvent, DisconnectEvent, FollowEvent, GiftEvent

        key = self.store.secret("tiktok_sign_key")
        if key:
            WebDefaults.tiktok_sign_api_key = key
        client = TikTokLiveClient(unique_id="@" + self.store.settings()["tiktok_username"].lstrip("@"))

        async def on_connect(_):
            self.state, self.detail = "Connected", "موصل غير رسمي"

        async def on_disconnect(_):
            self.state = "Not Connected"

        async def on_comment(e):
            self.engine.add_event("comment", e.user.nickname, e.comment)

        async def on_follow(e):
            self.engine.add_event("follow", e.user.nickname)

        async def on_gift(e):
            if not getattr(e, "streaking", False):    # thank once, when a gift streak ends
                self.engine.add_event("gift", e.user.nickname, e.gift.name)

        for event, handler in ((ConnectEvent, on_connect), (DisconnectEvent, on_disconnect),
                               (CommentEvent, on_comment), (FollowEvent, on_follow), (GiftEvent, on_gift)):
            client.add_listener(event, handler)
        return client

    async def _run(self):
        delay = 5
        while True:
            client = None
            try:
                client = self._client()
                await client.connect()
                self.state, self.detail = "Not Connected", "انتهى الاتصال، ستتم إعادة المحاولة"
                delay = 5
            except asyncio.CancelledError:
                if client:
                    await client.disconnect()
                raise
            except Exception as exc:
                self.state, self.detail = "Error", type(exc).__name__
            await asyncio.sleep(delay)
            delay = min(delay * 2, 120)
