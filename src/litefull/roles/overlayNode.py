import logging
import asyncio

#from kademlia_ext.network import PureNode

from kademlia.node import Node

from .blockchain_node import BlockchainNode
from ..rpc import RPCOverTCP

from kademlia_ext.network import PureNode

import yaml


log = logging.getLogger(__name__)  # pylint: disable=invalid-name

class OverlayNode(BlockchainNode,PureNode):

	def __init__(self, configFilePath, topologyFilePath, id=None, machines=0):
		with open(configFilePath, "r") as yamlfile:
			cfg = yaml.load(yamlfile, Loader=yaml.FullLoader)
		_ksize = cfg["kademlia"]["k_size"]
		PureNode.__init__(self,_ksize)
		super().__init__(configFilePath, topologyFilePath, id)
		

	@property
	def stats(self):
		stats = super().stats
		stats.update(super(RPCOverTCP,self).stats)
		return stats


	async def bootstrap_node_Storer(self, addr):
		addr=tuple(addr)
		result = await self.protocol.ping(addr, self.node.id,type(self).__name__)
		if result[0]:
			return self.protocol.router.add_contact(Node(result[1], addr[0], addr[1]))
		log.error("No ping for: %s", addr)
		return None


	#Chiamata durante il metodo listen
	async def _refresh_table(self):
		pass



	async def listen(self):
		ipAddr =[]
		ipAddr.append("10")
		ipAddr.append("1")
		ipAddr.append(str(int(self.id)//100))
		ipAddr.append(str(int(self.id)%100))
		self.ip=".".join(ipAddr)

		await super(RPCOverTCP,self).listen(self.port+1) #Kademlia listem
		await self.bind(self.port,self.ip)
		#log.trace("Listening on %s:%i", address, port)

	async def stop(self):
		super(RPCOverTCP,self).stop()  			#Stop kad Node
		await super().stop()					#Stop routing Node


	async def start_routing_table_kademlia(self):

		with open(self.topologyFilePath, "r") as yamlfile:
			neighborsdata = yaml.load(yamlfile, Loader=yaml.FullLoader)

		neighbors = neighborsdata["kademlia"][self.ip]
		kad_nodes = set(map(lambda x: (x,self.port+1) ,neighbors))
		#log.info("Contacts KAD: %s", kad_nodes)

		cos = list(map(self.bootstrap_node_Storer, kad_nodes))
		await asyncio.gather(*cos)
