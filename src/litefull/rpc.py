import asyncio
import pickle
import struct
import logging
import umsgpack
#from base64 import b64encode


import os
from rpcudp_ext.protocol import PatchedRPCProtocol
#from rpcudp.protocol import RPCProtocol


from hashlib import sha1

log = logging.getLogger(__name__)

class RPCOverTCP:
	__slots__ = () # required to avoid `__dict__` in subclasses
	# but slots cannot be allocated here, because we don't know the layout structure of subclasses
	# i.e. defining slots here breaks multiple inheritance (see RouterNode)
	# this causes `RPCOverTCP` to be an abstract class, but it's not an issue (this class is supposed to be abstract anyway)
	_future_slots = ("_timeout", "_connections", "_outstanding", "_locks", "_server", "_fastrpc", "_rpcserver", "_rpcproto", "_sender_port", "genaratorSeed", "_ip")

	def __init__(self, timeout=600):
		self._timeout = timeout
		self._connections = {}
		self._outstanding = dict()
		self._locks = dict()
		self._server = None
		self._fastrpc = _FastRequests(self)
		self._rpcserver = None
		self._rpcproto = None
		self.genaratorSeed = os.urandom(32)
		self._ip =""

	# @property
	# def stats(self):
	# 	stats = dict()
	# 	stats["rpcTCP_sends_sizes"] = []
	# 	stats["rpcTCP_receives_sizes"] = []
	# 	return stats
		
	async def bind(self, addr_port,ip):
		# tcp server
		self._server = await asyncio.start_server(self._connect, ip , addr_port, backlog=200)
		# udp server (based on rpcudp)
		listen_rpc = asyncio.get_event_loop().create_datagram_endpoint(lambda: self._fastrpc, local_addr=(ip,addr_port))
		self._rpcserver, self._rpcproto = await listen_rpc
		self._sender_port = addr_port
		self._ip=ip

	async def close(self):
		for f in self._outstanding.values():
			f.cancel()
		if self._server is not None:
			self._server.close()
			await self._server.wait_closed()
		if self._rpcserver is not None:
			self._rpcserver.close()


	def _timeout(self, msg_id):
		#args = (b64encode(msg_id), self._wait_timeout)
		log.error("TCP Did not receive reply for msg "
		"id %s (%s) within %i seconds",msg_id, struct.unpack("I", msg_id), self._timeout)
		self._outstanding[msg_id][0].set_result((False, None))
		del self._outstanding[msg_id]

	# server side
	async def _connect(self, reader, writer):
		self._locks[reader] = asyncio.Lock()
		try:
			while await self._handle_request(reader, writer):
				pass
		except Exception:
			log.exception("Resetting connection")
		finally:
			del self._locks[reader]
			writer.close()

	async def _handle_request(self, reader, writer):
		try:
			msgID, (method, sender, args) = await self._read_data(reader)
			log.trace("dispatching rpc method %s (%s) as requested by %s:%i", method, msgID, *sender)
		except asyncio.IncompleteReadError:
			log.error("Connection closed by client while reading request")
			return False # connection closed by client
		if not method.startswith("rpc_") or not hasattr(self, method):
			raise Exception(f"Invalid rpc method {method}")
		f = getattr(self, method)
		if not asyncio.iscoroutinefunction(f):
			raise Exception(f"Invalid rpc no Coroutine {f}")
		response = await f(sender, *args)
		await self._write_data(writer, msgID, response)
		return True

	# client side
	async def _handle_rpc(self, reader, writer, data):
		msgID = int.from_bytes(sha1(self.genaratorSeed+str.encode('newmessageid')).digest()[-4:], "big")
		self.genaratorSeed =  sha1(str.encode(str(msgID)+'newseed')).digest()
		f = asyncio.Future()
		self._outstanding[msgID] = f

		#log.trace("calling rpc with id %s", msgID)

		await self._write_data(writer, msgID, data)
		handle_response_future = asyncio.ensure_future(self._handle_response(reader, msgID))

		try:
			return await asyncio.wait_for(f, timeout=self._timeout)
		except (asyncio.TimeoutError, asyncio.CancelledError):
			if msgID in self._outstanding:
				del self._outstanding[msgID]
			handle_response_future.cancel()
			raise

	async def _handle_response(self, reader, callerID):
		try:
			msgID, data = await self._read_data(reader)
			#log.trace("received reply to rpc with id %s", msgID)
		except asyncio.IncompleteReadError as e:
			log.error("Connection closed while waiting for reply: %s", e)
			exp = Exception(f"Invalid reply, aborting rpc with id {callerID}")
			f = self._outstanding[callerID]
			if not f.done():
				f.set_exception(exp)
			del self._outstanding[callerID]
		else:
			if msgID in self._outstanding:
				f = self._outstanding[msgID]
				if not f.done():
					f.set_result(data)
				del self._outstanding[msgID]

	# stream handling
	async def _read_data(self, rstream):
		async with self._locks[rstream]:
			header = await rstream.readexactly(struct.calcsize("II"))
			msgID, size = struct.unpack("II", header)
			#log.error("Received data with msgID %s, size %d", msgID, size)
			try:
				raw_data = await rstream.readexactly(size)
			except asyncio.IncompleteReadError as ire:
				ricevuti = len(ire.partial)
				log.error(
					"RECEIVER: IncompleteReadError su msgID=%d: attesi %d, ricevuti %d byte (partial=%r)",
					msgID, size, ricevuti, ire.partial
				)
				raise
			#raw_data = await rstream.readexactly(size)
			#self.stats["rpcTCP_receives_sizes"].append(size+struct.calcsize("II"))
		return msgID, pickle.loads(raw_data)

	async def _write_data(self, wstream, msgID, data):
		raw_data = pickle.dumps(data)
		header = struct.pack("II", msgID, len(raw_data))
		#log.error("Sending data with msgID %s, size %d", msgID, len(raw_data))
		wstream.write(header)
		wstream.write(raw_data)
		#self.stats["rpcTCP_sends_sizes"].append(len(raw_data)+struct.calcsize("II"))
		await wstream.drain()

	# rpc wrapper


	def __getattr__(self, name):
		if name.startswith("_") or name.startswith("rpc_"):
			return getattr(super(), name)

		try:
			return getattr(super(), name)
		except AttributeError:
			if not hasattr(self, "rpc_" + name):
				try:
					return object.__getattribute__(self, name)
				except AttributeError:
					raise
				

		# handle udp rpc first and delegate to rpcudp library
		if hasattr(getattr(self, "rpc_" + name), "_fastrpc"):
			return getattr(self._rpcproto, name)

		async def func(address, *args):
			# find sender ip
			sender = self._ip, self._sender_port

			# handle rpc
			try:
				if address not in self._connections:
					fut = asyncio.open_connection(*address)
					self._connections[address] = await asyncio.wait_for(fut, timeout=self._timeout)
					self._locks[self._connections[address][0]] = asyncio.Lock()
			except asyncio.TimeoutError:
				log.debug("Connection to %s:%d timed out for rpc: %s", *address, name)
				return (False, None)
			except (ConnectionRefusedError, OSError):
				log.debug("Cannot connect to %s:%d for rpc: %s", *address, name)
				return (False, None)

			reader, writer = self._connections[address]
			#log.debug("calling rpc_%s to %s:%d", name, *address)

			try:

				response_data = await self._handle_rpc(reader, writer, ("rpc_" + name, sender, args))
				return (True, response_data)
			except asyncio.TimeoutError:
				log.trace("rpc request to %s:%d timed out %d: %s args %s", *address, self._timeout,name, args)
			except Exception:
				log.exception("rpc request to %s:%d failed: %s", *address, name)

			if address in self._connections:
				del self._connections[address]
			if reader in self._locks:
				del self._locks[reader]
			writer.close()
			return (False, None)

		return func


class _FastRequests(PatchedRPCProtocol):#RPCProtocol):
	def __init__(self, wrapped):
		super().__init__()
		self._wrapped = wrapped

	def __getattr__(self, name):
		if name.startswith("rpc_"):
			#log.debug("dispatching method %s in udp mode", name)
			return getattr(self._wrapped, name)
		#return super().__getattr__(name)

		def func(address, *args):
				msg_id = sha1(self.genaratorSeed+str.encode('newmessageid')).digest()
				self.genaratorSeed =  sha1(msg_id+str.encode('newseed')).digest()
				data = umsgpack.packb([name, args])
				if len(data) > 8192:
					raise MalformedMessage("Total length of function "
										   "name and arguments cannot exceed 8K")
				txdata = b'\x00' + msg_id + data

				self.transport.sendto(txdata, address)


		return func

	async def _accept_request(self, msg_id, data, address):
		#log.info("stateless UDP accept data")
		if not isinstance(data, list) or len(data) != 2:
			raise MalformedMessage("Could not read packet: %s" % data)
		funcname, args = data
		func = getattr(self, "rpc_%s" % funcname, None)
		if func is None or not callable(func):
			msgargs = (self.__class__.__name__, funcname)
			log.error("%s has no callable method "
						"rpc_%s; ignoring request", *msgargs)
			return

		if not asyncio.iscoroutinefunction(func):
			raise Exception(f"Invalid rpc no Coroutine {func}")
		
		await func(address, *args)

	


def FastRPC(fn):
	# random flag added to distinguish udp based RPC from tcp based
	fn._fastrpc = True
	return fn
