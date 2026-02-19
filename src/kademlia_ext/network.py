import logging

from random import sample
from kademlia.network import Server
from kademlia.node import Node
from kademlia.utils import digest


from .crawling import AuthenticatedSpiderCrawl
from .protocol import PatchedKademliaProtocol

log = logging.getLogger(__name__)

# add slots to the super class, otherwise we don't get slots on the overrider classes
Server.__slots__ = ("ksize", "alpha", "node", "transport", "protocol", "refresh_loop", "save_state_loop")

class PureNode(Server):
	# """
	# Patched kad server for representing a PureNode:
	# - neglect storage at this level
	# - but provide support for authenticated crawling for overriders
	# - provide relevant statistics
	# """

	__slots__ = () # no extra slots needed, but we need to declare the variable otherwise we don't get slots on overrider classes

	protocol_class = PatchedKademliaProtocol
	def __init__(self,ks):
		super().__init__(ksize=ks)
		

	

	# ==== STATS API ====

	@property
	def stats(self):
		stats = dict(self.protocol.stats)
		stats["nodeid"] = self.node.id.hex()
		#stats["closest"] = min(map(lambda node: node.distance_to(self.node), self.protocol.router.find_neighbors(self.node)), default = 2**160) / 2**160
		return stats


	# ==== UTILS =====

	def get_contacts(self, size):
		# """
		# Returns max `size` random contacts from the routing table
		# """
		nodes = self.protocol.router.get_all_contacts()
		try:
			nodes = sample(nodes, size)
		except ValueError:
			pass
		return map(lambda node: (node.ip, node.port), nodes)


	# ==== DHT API ====

	async def set(self, key, value):
		log.error("API method set() of PureNode is not supposed to be called directly!")

	async def set_digest(self, dkey, value):
		log.error("API method set_digest() of PureNode is not supposed to be called directly!")

	async def get(self, key):
		#node = Node(digest(key))
		node = Node(key)
		nearest = self.protocol.router.find_neighbors(node)
		if not nearest:
			log.warning("There are no known neighbors to get key %s", key.hex())
			return None
		spider = AuthenticatedSpiderCrawl(self.protocol, node, nearest, self.ksize, self.alpha)
		#log.error("Crawl for k %s, nearest: %s", key.hex(),nearest)

		return await spider.find("Creator")
