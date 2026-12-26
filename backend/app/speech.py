"""Cancellable speech jobs and resume of an interrupted paragraph."""
import asyncio

class SpeechController:
    def __init__(self):
        self.jobs = set()
        self.resume_after = False  # autopilot resumes after the answer
        self.current = None      # autopilot paragraph now playing
        self.interrupted = None  # paragraph to replay on resume

    def spawn(self, coro):
        task = asyncio.create_task(coro)
        self.jobs.add(task)
        task.add_done_callback(self.jobs.discard)
        return task

    def interrupt(self):
        if self.current:
            self.interrupted, self.current = self.current, None
        for task in list(self.jobs):
            if task is not asyncio.current_task():
                task.cancel()

    def take_interrupted(self):
        payload, self.interrupted = self.interrupted, None
        return payload
