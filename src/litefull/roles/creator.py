import logging
import asyncio
import numpy

from random import randint
from kademlia.utils import digest
from collections import defaultdict
from time import time
from statistics import mean

from .overlayNode import OverlayNode
from ..blockchain import Transaction, ProvenTransaction
from ..utils import  tag

import yaml


log = logging.getLogger(__name__)  # pylint: disable=invalid-name

class Creator(OverlayNode):
	__slots__ = ("_creator_stats", "c_freq")#"alpha_element",

	def __init__(self, configFilePath, topologyFilePath, id=None, machines=0):
		super().__init__(configFilePath, topologyFilePath, id)

		self._creator_stats = dict(
			query_depth = defaultdict(int),
			query = 0,
			query_avg_time = 0,
			propagated_transaction= 0,
		)

		self.queries_time = []
		self.transactions_to_validate = {} #ProvenTransaction -> number of blocks after receiving it before validation
		self.creatorsNumber = machines
		self.num_Elem = 2


		self.activity.on_start = lambda: self.activity.run_task(self.next_transaction_iteration())

		numpy.random.seed(id)
		with open(configFilePath, "r") as yamlfile:
			cfg = yaml.load(yamlfile, Loader=yaml.FullLoader)

		self.c_freq = cfg["mining"]["block_size"] / cfg["mining"]["block_time"]

	@property
	def stats(self):
		stats = super().stats
		stats.update(self._creator_stats)
		stats["query_avg_time"] = mean(self.queries_time) if self.queries_time else -1
		del stats["reply"]
		return stats


	# ==== MAIN API ====


	async def next_transaction_iteration(self):
		# -- extract waiting time and sleep

		t_wait_time = numpy.random.exponential(self.creatorsNumber / self.c_freq)
		self.log("Triggered next transaction iteration, will wait %.4f secs", t_wait_time, level=logging.DEBUG)
		await asyncio.sleep(t_wait_time)
		self.activity.run_task(self.new_transaction())
		self.activity.run_task(self.next_transaction_iteration())

	async def new_transaction(self):
		# -- extract involved state element
		kv_pairs = []
		for _ in range(self.num_Elem):
			i = randint(1,2)
			element = numpy.random.bytes(32)
			if i == 1:
				k = digest(randint(1,30))[:-2] + b'\x00\x00'
			else:
				x = randint(1,1000)
				k = digest(self.id * 1000 +x)
			kv_pairs.append((k, element))
		#element = digest((numpy.random.power(10,1) * 2**160-1).astype(int)) #kad ed eth usano identificativi da 160 bit (sha1)

		t, depths = await self.create_proven_transaction(kv_pairs)
		#self.log("Created transaction %s k-V1 %s\nk1Proof %s\n k-V2 %s\nk2Proof %s\n--- Depth = %s", tag(t), (kv_pairs[0][0].hex(),kv_pairs[0][1].hex()),t.proofs[0], (kv_pairs[1][0].hex(),kv_pairs[1][1].hex()),t.proofs[1], depths, level=logging.DEBUG)
		self.log("Created transaction %s k-V1 %s  k-V2 %s --- Depth = %s", tag(t), (kv_pairs[0][0].hex(),kv_pairs[0][1].hex()), (kv_pairs[1][0].hex(),kv_pairs[1][1].hex()), depths, level=logging.DEBUG)

		mind = min(depths)
		if mind < 0 :
			#self.log("Transaction %s is invalid, depth = %s, \nproof0= %s\nproof1= %s", tag(t), depths, t.proofs[0], t.proofs[1], level=logging.DEBUG)
			self.transactions_to_validate[t] = depths

		else:# stats (proof depth at query time)
			#self.log("Transaction %s is valid, depth = %s, \nproof0= %s\nproof1= %s", tag(t), depths, t.proofs[0], t.proofs[1], level=logging.DEBUG)
			self.update_query_depth_stats(depths)
			self.propagate_transaction(t)


	async def create_proven_transaction(self, key_value_pairs):
		#log.trace("Creating a new transaction for key %s", tag(key))
		#self.log("Creating a new transaction for key %s", tag(key))
		t = Transaction(key_value_pairs)
		proofs = []
		depths = []
		for key, _ in key_value_pairs:
			p, d = await self._query(key)
			proofs.append(p)
			depths.append(d)
		return ProvenTransaction(t, proofs) , depths


	# ==== Helper functions ====

	async def _query(self, key):
		#key_tag = tag(key)
		#log.trace("Query   : key %s to  our PureNode", key)
		self._creator_stats["query"] += 1
		start = time()
		data = await self.get(key)

		self.queries_time.append(int((time()-start)*1000))

		assert data is not None

		return data, self.blockchain.last_block.id - data.block_id



	def add_block(self, block):
		added = self.blockchain.add_block(block)
		if added:
			self.refresh_invalid_transactions()
		return added


	def refresh_invalid_transactions(self):
		to_keep = {}
		for proven_transaction, depths in self.transactions_to_validate.items():
			_, proofs = proven_transaction
			if all(p.block_hash in self.blockchain.chain.keys() for p in proofs):
				self.update_query_depth_stats(depths)
				self.propagate_transaction(proven_transaction)
			else:
				to_keep[proven_transaction] = depths
		self.transactions_to_validate = to_keep

	def update_query_depth_stats(self,depths):
		for depth in depths:
			self._creator_stats["query_depth"][depth] += 1
		self._creator_stats["propagated_transaction"] += 1
