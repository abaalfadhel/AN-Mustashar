"""Autonomous talk loop. One sentence is spoken at a time, so audio can never overlap."""
import asyncio, heapq, itertools, time
from collections import deque

from .classify import classify, GIFT, GREETING, RELATED
from . import voice

MAX_QUEUE, STALE_AFTER = 50, 120


class Engine:
    def __init__(self, store, ai, hub):
        self.store, self.ai, self.hub = store, ai, hub
        self.task = None
        self.queue, self._seq = [], itertools.count()
        self.segment, self.topic, self.segment_index = deque(), "", 0
        self.recent = deque(maxlen=60)
        self.reply_times, self.ai_times = deque(), deque()
        self.log = deque(maxlen=200)
        self.stats = {"comments": 0, "answers": 0, "gifts": 0}
        self.started_at, self.error = None, ""
        self.pending = {}          # utterance id -> future
        self._stopping = False
        self.audio = {}            # utterance id -> mp3 bytes

    # ---- events -------------------------------------------------------
    def add_event(self, kind, user, text="", demo=False):
        user, text = str(user)[:40], str(text)[:300]
        priority = None
        if kind == "comment":
            self.stats["comments"] += 1
            priority = classify(text, self.topic)
        elif kind == "gift":
            self.stats["gifts"] += 1
            priority = GIFT
        elif kind == "follow":
            priority = GREETING
        self._log(kind, user, text, demo)
        if priority is not None:
            heapq.heappush(self.queue, (priority, next(self._seq), time.monotonic(), kind, user, text))
            if len(self.queue) > MAX_QUEUE:
                self.queue = heapq.nsmallest(MAX_QUEUE, self.queue)
        return priority

    def _log(self, kind, user, text, demo=False):
        entry = {"kind": kind, "user": user, "text": text, "demo": demo, "at": time.time()}
        self.log.append(entry)
        self.hub.publish({"type": "log", **entry})

    def _next_event(self, segment_done):
        now = time.monotonic()
        self.queue = [e for e in self.queue if now - e[2] < STALE_AFTER]
        heapq.heapify(self.queue)
        if not self.queue:
            return None
        s = self.store.settings()
        while self.reply_times and now - self.reply_times[0] > 60:
            self.reply_times.popleft()
        if len(self.reply_times) >= s["replies_per_minute"]:
            return None
        priority = self.queue[0][0]
        may_interrupt = s["allow_interrupt"] and priority <= RELATED
        if not segment_done and not may_interrupt:
            return None
        self.reply_times.append(now)
        return heapq.heappop(self.queue)

    # ---- speaking -----------------------------------------------------
    async def say(self, text, anim="talking", kind="segment"):
        if self._stopping:
            return
        uid = str(next(self._seq))
        s = self.store.settings()
        audio = None
        if s["voice_provider"] != "browser":
            audio = await asyncio.to_thread(voice.synthesize, self.store, text)
            self.audio[uid] = audio
        future = asyncio.get_running_loop().create_future()
        self.pending[uid] = future
        self.hub.publish({"type": "speak", "id": uid, "text": text, "anim": anim, "kind": kind,
                          "audio": f"/api/audio/{uid}" if audio else None,
                          "rate": s["speech_rate"], "pitch": s["pitch"], "volume": s["volume"],
                          "voice": s["voice_name"]}, stage=True)
        try:
            await asyncio.wait_for(future, timeout=15 + len(text) / 5)
        except asyncio.TimeoutError:
            self.hub.publish({"type": "stop"}, stage=True)
        finally:
            self.pending.pop(uid, None)
            self.audio.pop(uid, None)

    def done(self, uid):
        future = self.pending.get(uid)
        if future and not future.done():
            future.set_result(True)

    def _spend_ai_call(self):
        now = time.monotonic()
        while self.ai_times and now - self.ai_times[0] > 3600:
            self.ai_times.popleft()
        if len(self.ai_times) >= self.store.settings()["max_ai_calls_per_hour"]:
            raise RuntimeError("وصلت إلى حد طلبات الذكاء في الساعة")
        self.ai_times.append(now)

    async def _answer(self, event):
        _, _, _, kind, user, text = event
        if kind == "gift":
            parts, anim = [f"شكراً يا {user} على الهدية، {text}."], ("happy" if self.stats["gifts"] % 2 else "clap")
        elif kind == "follow":
            parts, anim = [f"أهلاً بك يا {user} في البث."], "greeting"
        else:
            self.hub.publish({"type": "anim", "anim": "reaction"}, stage=True)
            await asyncio.sleep(0.8)
            self.hub.publish({"type": "anim", "anim": "thinking"}, stage=True)
            self._spend_ai_call()
            parts, anim = await asyncio.to_thread(self.ai.reply, user, text), "talking"
        for part in parts:
            await self.say(part, anim, "reply")
        self.stats["answers"] += 1
        self._log("answer", user, " ".join(parts))

    async def step(self):
        """One decision: answer an event, or speak the next sentence of the segment."""
        event = self._next_event(segment_done=not self.segment)
        if event:
            resume = bool(self.segment) and event[3] == "comment"
            await self._answer(event)
            if resume:
                await self.say("نرجع لموضوعنا.", kind="resume")
            return
        if not self.segment:
            demo = self.store.settings()["ai_provider"] == "demo"
            if not demo:
                self._spend_ai_call()
            topic, parts = await asyncio.to_thread(self.ai.segment, self.segment_index, list(self.recent))
            self.segment_index += 1
            if not demo:
                parts = [p for p in parts if p not in self.recent]
            self.topic, self.segment = topic, deque(parts)
            return
        sentence = self.segment[0]
        await self.say(sentence)
        self.segment.popleft()
        self.recent.append(sentence)

    async def _run(self):
        failures = 0
        while not self._stopping:
            if not self.hub.has_stage():       # no viewer of the stage page: spend nothing
                await asyncio.sleep(0.5)
                continue
            try:
                await self.step()
                failures, self.error = 0, ""
                await asyncio.sleep(self.store.settings()["pause_seconds"])
            except Exception as exc:           # messages here never contain keys
                failures += 1
                self.error = str(exc) if isinstance(exc, RuntimeError) else type(exc).__name__
                self._log("error", "system", self.error)
                if failures >= 5:
                    self.started_at = None
                    return
                await asyncio.sleep(min(2 ** failures, 30))

    @property
    def running(self):
        return bool(self.task and not self.task.done())

    def start(self):
        if not self.running:
            self._stopping = False
            self.started_at, self.error = time.time(), ""
            self.task = asyncio.create_task(self._run())

    async def stop(self, emergency=False):
        self._stopping = True
        if self.task:
            self.task.cancel()
        for future in list(self.pending.values()):
            if not future.done():
                future.cancel()
        if self.task:
            await asyncio.gather(self.task, return_exceptions=True)
        self.task, self.started_at = None, None
        self.hub.publish({"type": "stop"}, stage=True)
        if emergency:
            self.queue.clear()
            self.segment.clear()

    def snapshot(self):
        return {"running": self.running, "topic": self.topic, "queue": len(self.queue),
                "error": self.error, "uptime": int(time.time() - self.started_at) if self.started_at else 0,
                "stage": self.hub.has_stage(), **self.stats}
