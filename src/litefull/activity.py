import asyncio
import logging
import os


log = logging.getLogger(__name__)  # pylint: disable=invalid-name





class ActivityStopped(Exception):
	pass

class ActivityManager:
	# """
	# 	Class for handling common activity tasks and centralized logging.
	# """

	__slots__ = ("id", "on_start", "running", "last_blk", "tasks")

	def __init__(self, id, on_start=None):
		self.id        = id
		self.on_start  = on_start
		self.running   = False
		self.tasks     = set()

	def log(self, fmt, *args, level=logging.INFO):
		log.log(level, "[node_%s] " + fmt, self.id, *args)




	def start_activity(self):
		self.log("Run Activity", level=logging.TRACE)
		if self.running :
			self.log("Ignoring start_activity request, already running", level=logging.DEBUG)
			return False
		self.running = True
		if self.on_start is not None:
			self.on_start()
		return True

	def stop_activity(self):
		#self.running = False
		return self._stopped_activity()

	def clear_tasks(self):
		for t in self.tasks:
			t.cancel()
		self.tasks.clear()

	def ensure_running(self):
		if not self.running:
			raise ActivityStopped

	def run_task(self, coro):
		if not self.running:
			self.log("Not running task %s, activity is not running", coro.__name__, level=logging.DEBUG)
			return
		async def wrapper():
			try:
				await self._schedule(coro)
			except ActivityStopped:
				self.log("Detected stopped activity, aborting %s", coro.__name__, level=logging.DEBUG)
				self._stopped_activity()
		asyncio.ensure_future(wrapper())

	def _schedule(self, coro):
		async def scheduler():
			t = asyncio.ensure_future(coro)
			self.tasks.add(t)
			try:
				return await t
			except asyncio.CancelledError:
				pass
			finally:
				self.tasks.discard(t)
		return asyncio.ensure_future(scheduler())

	def _stopped_activity(self):
		if not self.running:
			return False
		#self.log("Stopping activity", level=logging.TRACE)
		self.clear_tasks()
		self.running = False
		return True
