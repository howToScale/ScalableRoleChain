import asyncio
from kademlia.routing import RoutingTable


class PatchedRoutingTable(RoutingTable):
	@property
	def number_of_contacts(self):
		count = 0
		for b in self.buckets:
			count += len(b.nodes)
		return count
	
	@property
	def get_backets_fill_status(self):
		return [[node.hex() for node in bucket.nodes] for bucket in self.buckets]

	def get_all_contacts(self):
		nodes = set()
		for b in self.buckets:
			nodes.update(b.get_nodes())
		return nodes

	def add_contact(self, node):
		index = self.get_bucket_for(node)
		bucket = self.buckets[index]

		# this will succeed unless the bucket is full
		if bucket.add_node(node):
			return

		# removed "or bucket.depth() % 5 != 0"
		if bucket.has_in_range(self.node):
			self.split_bucket(index)
			self.add_contact(node)
		else:
			asyncio.ensure_future(self.protocol.call_ping(bucket.head()))
