import logging
from collections import Counter


from kademlia.crawling import ValueSpiderCrawl, SpiderCrawl, RPCFindResponse
from kademlia.utils import gather_dict

log = logging.getLogger(__name__)




class AuthenticatedSpiderCrawl(ValueSpiderCrawl):

	def __init__(self, *args, **kwargs):
		super().__init__(*args, **kwargs)


	async def _find(self, rpcmethod, node_type):
		
		# Get either a value or list of nodes.
		# Args:
		# 	rpcmethod: The protocol's callfindValue or call_find_node.
		# The process:
		#   1. calls find_* to current ALPHA nearest not already queried nodes,
		# 	 adding results to current nearest list of k nodes.
		#   2. current nearest list needs to keep track of who has been queried
		# 	 already sort by nearest, keep KSIZE
		#   3. if list is same as last time, next call should be to everyone not
		# 	 yet queried
		#   4. repeat, unless nearest list has all been queried, then ur done
		
		count = self.alpha
		if self.nearest.get_ids() == self.last_ids_crawled:
			count = len(self.nearest)
		self.last_ids_crawled = self.nearest.get_ids()
		dicts = {}
		for peer in self.nearest.get_uncontacted()[:count]:
			dicts[peer.id] = rpcmethod(peer, self.node,node_type)
			self.nearest.mark_contacted(peer)
		found = await gather_dict(dicts)
		return await self._nodes_found(found, node_type)

	async def find(self, node_type):
		
		# Find either the closest nodes or the value requested.
		return await self._find(self.protocol.call_find_value,node_type)

	async def _handle_found_values(self, values, node_type):
		# """
		# Filter out invalid values, if no values are left retrigger find()
		# """
		#value = self._value_validator(self.node.id, values)
		value_counts = Counter(values)
		#if len(value_counts) != 1:
		#log.warning("Got multiple values for key %i: %s",self.node.long_id, str(values))
		value = value_counts.most_common(1)[0][0]



		return value

	async def _nodes_found(self, responses, node_type):
		# """
		# Handle the result of an iteration in _find.
		# """
		toremove = []
		found_values = []
		for peerid, response in responses.items():
			response = RPCFindResponse(response)
			if not response.happened():
				toremove.append(peerid)
			elif response.has_value():
				found_values.append(response.get_value())
			else:
				peer = self.nearest.get_node(peerid)
				self.nearest_without_value.push(peer)
				self.nearest.push(response.get_node_list())
		#self.nearest.remove(toremove)

		if found_values:
			return await self._handle_found_values(found_values, node_type)
		if self.nearest.have_contacted_all():
			# not found!
			return None
		return await self.find(node_type)


class NodeSpiderCrawlStorer(SpiderCrawl):

	async def _find(self, rpcmethod, node_type):
		# """
		# Get either a value or list of nodes.
		# Args:
		# 	rpcmethod: The protocol's callfindValue or call_find_node.
		# The process:
		#   1. calls find_* to current ALPHA nearest not already queried nodes,
		# 	 adding results to current nearest list of k nodes.
		#   2. current nearest list needs to keep track of who has been queried
		# 	 already sort by nearest, keep KSIZE
		#   3. if list is same as last time, next call should be to everyone not
		# 	 yet queried
		#   4. repeat, unless nearest list has all been queried, then ur done
		# """
		#log.warning("crawling network with nearest: %s", str(tuple(self.nearest)))
		count = self.alpha
		if self.nearest.get_ids() == self.last_ids_crawled:
			count = len(self.nearest)
		self.last_ids_crawled = self.nearest.get_ids()

		dicts = {}
		for peer in self.nearest.get_uncontacted()[:count]:
			dicts[peer.id] = rpcmethod(peer, self.node,node_type)
			self.nearest.mark_contacted(peer)
		found = await gather_dict(dicts)
		return await self._nodes_found(found, node_type)

	async def find(self, node_type):
		# """
		# Find the closest Storer nodes.
		# """
		return await self._find(self.protocol.call_find_node, node_type)

	async def _nodes_found(self, responses,node_type):
		# """
		# Handle the result of an iteration in _find.
		# """
		#log.warning("\nnode Found\n\n niarest %s",str(list(self.nearest)))
		toremove = []
		for peerid, response in responses.items():
			response = RPCFindResponse(response)
			if not response.happened():
				toremove.append(peerid)
			else:
				self.nearest.push(response.get_node_list())
		self.nearest.remove(toremove)

		if self.nearest.have_contacted_all():
			return list(self.nearest)
		return await self.find(node_type)
