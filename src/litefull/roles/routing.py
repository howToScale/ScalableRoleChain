import asyncio
import logging
import hashlib
import json
from subprocess import run
#from sys import exit
import code
from signal import SIGCONT

from expiringdict import ExpiringDict

from ..rpc import RPCOverTCP, FastRPC
from ..activity import ActivityManager
from ..utils import find_own_ip,tag


import yaml

log = logging.getLogger(__name__)  # pylint: disable=invalid-name



class RouterNode(RPCOverTCP):
	__slots__ = ("seed","id", "node_id", "_contacts", "activity", "machines", "_cache",
				"b_propagation_attempts", "txCont", "ip", "port","topologyFilePath"
				) + RPCOverTCP._future_slots
	def __init__(self, configFilePath, topologyFilePath, id=None, machines=0):

		with open(configFilePath, "r") as yamlfile:
			cfg = yaml.load(yamlfile, Loader=yaml.FullLoader)

		RPCOverTCP.__init__(self,cfg["rpc_timeout"])


		# --- gossip cache ---
		self._cache =  ExpiringDict(cfg["expiringDict"]["max_len"], cfg["expiringDict"]["max_age_seconds"])


		# ------ initial values -----

		self.seed           = cfg["seed"]
		self.id             = id
		self.node_id        = hashlib.sha1((find_own_ip(id) + "|" + str(self.seed)).encode()).digest()
		self._contacts      = set()
		self.activity       = ActivityManager(id)
		self.machines   	= machines
		self.b_propagation_attempts     = cfg["network"]["block_propagation_attempts"]
		self.txCont			= 0
		self.port 			=cfg["network"]["defPort"]
		self.topologyFilePath = topologyFilePath
		self.ip 			= None



	# a function to log in the central logging (don't abuse, otherwise it becomes noisy)
	def log(self, *args, **kwargs):
		self.activity.log(*args, **kwargs)

	@property
	def stats(self):
		stats = dict()
		stats["role"] = str(type(self))
		stats["known_nodes"] = len(self._contacts)
		stats["tx_propagated"] = self.txCont
		# stats.update(super().stats)
		return stats

	# ===== Setup =====

	async def listen(self):
		ipAddr =[]
		ipAddr.append("10")
		ipAddr.append("1")
		ipAddr.append(str(int(self.id)//100))
		ipAddr.append(str(int(self.id)%100))
		self.ip=".".join(ipAddr)
		await self.bind(self.port,self.ip)
		#log.trace("Listening on %s:%i", address, port)

	async def stop(self):
		await self.close()


	async def bootstrap(self):


		run('../bin/AutoARPD/autoarpd 02:42:ip1:ip2:ip3:ip4' , shell=True, check=True)

		#log.trace("Bootstrapping %s, waiting for SIGCONT", type(self).__name__)

		pause_until_sigcont = asyncio.Future()
		asyncio.get_event_loop().add_signal_handler(SIGCONT, lambda: pause_until_sigcont.set_result(None))
		await pause_until_sigcont
		asyncio.get_event_loop().remove_signal_handler(SIGCONT)

		#log.trace("Bootstrapping %s, SIGCONT Received", type(self).__name__)


		await self.start_routing_table()
		await self.start_routing_table_kademlia()

		# Create flag file to signal bootstrap completion
		log.info("BOOTSTRAP_COMPLETE node_id=%s", self.id)

		#self.log("Successfully bootstrapped %s.", type(self).__name__, level=logging.DEBUG)


	# ==== MAIN API ====

	async def start_routing_table(self):
		with open(self.topologyFilePath, "r") as yamlfile:
			neighborsdata = yaml.load(yamlfile, Loader=yaml.FullLoader)

		neighbors = neighborsdata["p2p_litefull"][self.ip]
		self._contacts=set(map(lambda x: (x,self.port) ,neighbors))

		for i in neighbors:
			#self.hello_neighbor((i,self.port))
			await self.hello_neighborTCP((i,self.port))

	async def start_routing_table_kademlia(self):
		pass

	# ---- Activity ----

	def start_activity(self):
		if not self._contacts:
			self.log("ERROR start activity (NO CONTACTS)", level=logging.ERROR)
		else:
			self.activity.start_activity()

	def stop_activity(self):
		self.activity.stop_activity()

		self.get_stats()



	# ---- Gossiping ----

	def propagate_transaction(self, transaction, sender=None):
		#t_tag = tag(transaction)

		if (self.activity.running and self._newly_seen_transaction(transaction)):
			nodes = self._get_contacts(sender)
			log.trace("NODE %s :Attempting to propagate transaction %s to nodes %s", self.id, tag(transaction), nodes)
			self.txCont +=1
			for target in nodes:
				self.push_transaction(target, transaction)
		else:
			log.trace("NODE %s :NO transaction %s propagation", self.id, tag(transaction))



	def propagate_block(self, block, sender=None):
		#block_tag = tag(block)
		if (self.activity.running and self._newly_seen_block(block)):
			nodes = self._get_contacts(sender)
			log.trace("Attempting to propagate block %s to nodes %s", tag(block), nodes)

			async def propagator(target):
				for _ in range(self.b_propagation_attempts):
					done, _ = await self.push_block(target, block)
					if done:
						log.trace("Pushed block %s to node %s:%i", tag(block), *target)
						return True
					await asyncio.sleep(5)
				self.log("Node %s:%i did not reply to can_push_block after %i attempts", *target, self.b_propagation_attempts, level=logging.DEBUG)
				return False

			async def propagate_and_check():
				queries = map(propagator, nodes)
				if not any(await asyncio.gather(*queries)):
					self.log("Could not propagate block %s!", tag(block), level=logging.ERROR)
					#self.stop_activity()

			if nodes:
				asyncio.ensure_future(propagate_and_check())





	# ===== Helper internal functions =====

	def _get_contacts(self, sender):
		return [*filter(lambda node: node != sender, self._contacts)]

	# ---- methods for gossip caching, override in other roles ----
	def _newly_seen_transaction(self, transaction):
		was_new = transaction not in self._cache
		self._cache[transaction] = True
		#log.info("cache size %d", len(self._cache))
		#log.info("TTL %s", self._cache.ttl(transaction))
		return was_new

	def _newly_seen_block(self, block):
		was_new = block.root_hash not in self._cache
		self._cache[block.root_hash] = True
		return was_new

	# ===== RCP methods =====

	## ----- utils -----

	

	def get_stats(self):
		stats = dict()
		stats.update(self.stats)
		name = "../run/allStats/node_"+str(self.id)+".json"
		with open(name, "w") as f:
			print(json.dumps(stats,default=lambda x:"not Ser"),file=f)


	## ----- gossip -----
	@FastRPC
	async def rpc_push_transaction(self, sender, proven_transaction):
		log.trace("NODE %s: Received transaction %s from node %s:%i",self.id, tag(proven_transaction), *sender)
		self.propagate_transaction(proven_transaction, sender)



	async def rpc_push_block(self, sender, block):
		#self.log("Received block with root-hash %s from %s:%i", tag(block), *sender, level=logging.TRACE)
		log.trace("Received block with root-hash %s from %s:%i", tag(block), *sender)
		self.propagate_block(block, sender)


	#await asyncio.gather(*map(lambda x: self.hello_neighbor(x), n))
	@FastRPC
	async def rpc_hello_neighbor(self, sender):
		self.log("New Neighbor %s:%i", *sender, level=logging.TRACE)

	async def rpc_hello_neighborTCP(self, sender):
		self.log("TCP channel request from %s:%i", *sender, level=logging.TRACE)
