import logging

from statistics import mean


from .routing import RouterNode
from ..blockchain import Blockchain
import yaml


log = logging.getLogger(__name__)  # pylint: disable=invalid-name

class BlockchainNode(RouterNode):
	__slots__ = ["blockchain"]

	def __init__(self,configFilePath, topologyFilePath, id=None):
		super().__init__(configFilePath, topologyFilePath, id)
		with open(configFilePath, "r") as yamlfile:
			cfg = yaml.load(yamlfile, Loader=yaml.FullLoader)
		self.blockchain = Blockchain(cfg["network"]["max_blockchain_length"])



	@property
	def stats(self):
		stats = super().stats
		stats["blockchain_keys"] = []
		val = self.blockchain.blockdelay.values()
		if val:
			stats["blockchain_avg_delays"] = mean(val) #list(val)
		for b in list(self.blockchain.chain.values()):
			stats["blockchain_keys"] = [k.hex() for t in b.transactions for k,_ in t.key_value_Pairs ]
		stats.update(self.blockchain.stats)
		return stats



	# ==== HELPER FUNCTIONS (gossip cache) ====

	def _newly_seen_block(self, block):
		return self.add_block(block)
