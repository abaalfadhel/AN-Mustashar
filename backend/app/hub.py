"""Fan-out to browsers. Only the newest stage page receives audio; studio pages receive live audience events."""
import asyncio


class Hub:
    def __init__(self):
        self.panels, self.studios, self.stage = set(), set(), None

    def connect(self, role):
        q = asyncio.Queue(maxsize=200)
        if role == "stage":
            if self.stage:
                self._put(self.stage, {"type": "replaced"})
            self.stage = q
        elif role == "studio":
            self.studios.add(q)
        else:
            self.panels.add(q)
        return q

    def disconnect(self, q):
        self.panels.discard(q)
        self.studios.discard(q)
        if self.stage is q:
            self.stage = None

    def has_stage(self):
        return self.stage is not None

    def has_studio(self):
        return bool(self.studios)

    def publish(self, message, stage=False):
        if stage:
            targets = [self.stage]
        else:
            targets = list(self.panels)
            if message.get("type") == "log" and message.get("kind") in ("comment", "gift", "follow"):
                targets.extend(self.studios)
        for q in targets:
            if q:
                self._put(q, message)

    @staticmethod
    def _put(q, message):
        if q.full():
            q.get_nowait()
        q.put_nowait(message)
