import logging



from rpcudp_ext.protocol import PatchedRPCProtocol

from kademlia.protocol import KademliaProtocol
from kademlia.node import Node

from .routing import PatchedRoutingTable



log = logging.getLogger(__name__)


class PatchedKademliaProtocol(PatchedRPCProtocol,KademliaProtocol):

	def __init__(self, source_node, storage, ksize):
		PatchedRPCProtocol.__init__(self)
		KademliaProtocol.__init__(self, source_node, storage, ksize)
		self.router = PatchedRoutingTable(self, ksize, source_node)
		self.reply = 0 

	@property
	def stats(self):
		stats = dict()
		stats["reply"] = self.reply
		stats["known_Storer"] = self.router.number_of_contacts
		stats["buckets_fill_status"] = self.router.get_backets_fill_status
		return stats


	# === OVERRIDES ===

	async def rpc_store(self, sender, nodeid, key, value):
		# ignore storing calls
		#log.debug("discarding store request from %s (not using kademlia's store mechanism)", sender)
		return True

	async def rpc_find_value(self, sender, nodeid, key, node_type):
		source = Node(nodeid, sender[0], sender[1])
		self.welcome_if_new(source, node_type)
		value = self.storage.get(key, None)
		if value is None:
			val = await self.rpc_find_node(sender, nodeid, key, node_type)
		else:
			val = {'value': value}
			self.reply += 1
		return val



	async def call_find_value(self, node_to_ask, node_to_find, node_type):
		address = (node_to_ask.ip, node_to_ask.port)
		result = await self.find_value(address, self.source_node.id,
									   node_to_find.id, node_type)
		#return self.handle_call_response(result, node_to_ask)
		return self.handle_call_response(result, node_to_ask)



	async def call_ping(self, node_to_ask):
		address = (node_to_ask.ip, node_to_ask.port)
		result = await self.ping(address, self.source_node.id,"Storer")
		return self.handle_call_response(result, node_to_ask)

	async def rpc_ping(self, sender, nodeid, node_type):
		source = Node(nodeid, sender[0], sender[1])
		self.welcome_if_new(source, node_type)
		return self.source_node.id

	def welcome_if_new(self, node, node_type ="Storer"):

		#log.warning("NODE = %s, TYPE = %s",node,node_type)
		if node_type !="Storer" or not self.router.is_new_node(node):
			return
		#log.debug("never seen the Storer %s before, adding to router", node)

		self.router.add_contact(node)



	async def call_find_node(self, node_to_ask, node_to_find, node_type):
		address = (node_to_ask.ip, node_to_ask.port)
		result = await self.find_node(address, self.source_node.id,
									  node_to_find.id,node_type)
		return self.handle_call_response(result, node_to_ask)


	async def rpc_find_node(self, sender, nodeid, key, node_type):
		#log.debug("finding neighbors of %i in local table Storer", int(nodeid.hex(), 16))
		source = Node(nodeid, sender[0], sender[1])
		self.welcome_if_new(source, node_type)
		node = Node(key)
		#log.trace("My Storage routing table = \n %s", str(self.router.get_all_contacts()))
		neighbors = self.router.find_neighbors(node, exclude=source)
		#log.trace("\n\nneighbors:\n\n %s"+str(list(map(tuple, neighbors))))
		return list(map(tuple, neighbors))
