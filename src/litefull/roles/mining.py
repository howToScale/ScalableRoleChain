import asyncio
import logging

from collections import defaultdict
from itertools import repeat, starmap
#from time import time

from .blockchain_node import BlockchainNode
from ..blockchain import  ProvenTransaction
from ..utils import tag
import yaml



log = logging.getLogger(__name__)  # pylint: disable=invalid-name


class Miner(BlockchainNode):
	__slots__ = ("pool", "invalid_pool", "_miner_stats", "inTxsStats", "block_time", "block_size", "minersNumber")

	def __init__(self, configFilePath, topologyFilePath, id=None, machines=0):
		super().__init__(configFilePath, topologyFilePath, id)
		with open(configFilePath, "r") as yamlfile:
			cfg = yaml.load(yamlfile, Loader=yaml.FullLoader)

		self.block_time = cfg["mining"]["block_time"]
		self.block_size = cfg["mining"]["block_size"]

		self.minersNumber = machines
		# pool contains only valid transactions
		self.pool = set()
		# collect invalid transactions (they might become valid in future)
		self.invalid_pool = set()

		self._miner_stats = dict(
			mining_depth = defaultdict(int)
		)
		#log.info("print DEBUG INFO:\n %s\n\n\n",dir(self.blockchain.last_block))

		self.activity.on_start = lambda: asyncio.ensure_future(self.trigger_mining(self.blockchain.last_block.root_hash))

		class IncomingTransactionsStats():
			def __init__(self):
				self.total = 0
				self.new = 0
				self.alreadyInPool = 0
				self.alreadyInChain = 0
				self.invalid = 0
			def __str__(self):
				return f"incoming Txs stats: tot={self.total}, new={self.new}, alreadyInPool={self.alreadyInPool}, alreadyInChain={self.alreadyInChain}, invalid={self.invalid}"

		self.inTxsStats = IncomingTransactionsStats()


	@property
	def stats(self):
		stats = super().stats
		stats.update(self._miner_stats)
		stats.update(vars(self.inTxsStats))
		return stats


	# ==== MAIN API ====

	def add_block(self, block):
		#self.log("Received block %s", tag(block), level=logging.DEBUG)
		added = self.blockchain.add_block(block)
		if added:
			self.remove_from_pool(block.transactions)
			self.refresh_invalid_transactions()
			asyncio.ensure_future(self.trigger_mining(block.root_hash))
		return added

	# ---- Mining API ----

	def add_transaction_to_pool(self, proven_transaction):
		t, p = proven_transaction

		self.inTxsStats.total += 1
		#t_start = time()
		if proven_transaction in self.pool or proven_transaction in self.invalid_pool:
			log.trace("Transaction %s is already in the pool, ignoring.", tag(t))
			self.inTxsStats.alreadyInPool += 1
			return False

		if self.blockchain.has_transaction(t):
			log.trace("Trying to add to pool already mined transaction %s, discarding", tag(t))
			self.inTxsStats.alreadyInChain += 1
			return False

		if not self.blockchain.valid_proofs(t.key_value_Pairs, p):
			self.invalid_pool.add(proven_transaction)
			self.inTxsStats.invalid += 1
			self.log("Trying to add to pool transaction %s with an invalid \nproof0=%s\nproof1=%s", tag(t),p[0],p[1],level=logging.DEBUG)
			#log.trace(f"Incoming Tx stats: {self.inTxsStats}")
			return True

		#t_end = time()
		self.log("validated transaction %s",tag(t),level=logging.TRACE) # in %.6f seconds", tag(t), t_end - t_start)
		self.inTxsStats.new += 1
		self.pool.add(proven_transaction)
		return True

	def remove_from_pool(self, transactions):
		pt = starmap(ProvenTransaction, zip(transactions, repeat(None)))
		self.pool.difference_update(pt)

	def refresh_invalid_transactions(self):
		collected = set() # needed because we cannot remove items from a set while iterating over it
		for proven_transaction in self.invalid_pool:
			t, p = proven_transaction
			if self.blockchain.valid_proofs(t.key_value_Pairs, p):
				collected.add(proven_transaction)
		self.invalid_pool.difference_update(collected)
		self.pool.update(collected)

	async def mine_block(self):
		if len(self.pool) == 0:
			return

		pool_snapshot = sorted(self.pool)
		self.pool = set()

		# stats (proof depth at mining time)
		for _,proofs in pool_snapshot:
			for p in proofs:
				where = self.blockchain.last_block.id - p.block_id
				self._miner_stats["mining_depth"][where] += 1


		self.log(f"Mining next block in {self.block_time} secs. Picked {len(pool_snapshot)} transactions.", level=logging.INFO)
		#self.log(f"transactions keys:\n{[e[0].hex() for t,_ in pool_snapshot for e in t.key_value_Pairs]}", level=logging.INFO)
		await asyncio.sleep(self.block_time)
		# delegate actual block creation to blockchain
		return self.blockchain.create_block(pool_snapshot)

	# ---- Activity API ----

	async def trigger_mining(self, prev_block_hash):
		chosenID = int.from_bytes(prev_block_hash, byteorder="big") % self.minersNumber +1
		myID = self.id
		#self.log("Received block %s. Checking if we are the miner for this round (%d == %d ((%d)))", tag(prev_block_hash), myID, chosenID, miners, level=logging.WARNING)
		if myID == chosenID:
			#self.log("Received block %s.",tag(prev_block_hash), level=logging.DEBUG)
			self.activity.run_task(self.next_mining_iteration())

	async def next_mining_iteration(self):
		# -- mine block
		#self.log(f"Mining next block... blockchain length: {len(self.blockchain.chain)}", level=logging.INFO)
		while True:
			self.activity.ensure_running()
			b = await self.mine_block()
			# -- check if any block was mined at all
			if b is not None: break
			self.log(f"Pool is still empty, retrying in {self.block_time} secs...",  level=logging.INFO)
			await asyncio.sleep(self.block_time)
		# -- propagate block
		self.log(f"Mined and propagating block {tag(b)}", level=logging.INFO)
		self.propagate_block(b) # once created, activity stop should not affect block propagation


	# ==== HELPER FUNCTIONS (gossip cache) ====

	def _newly_seen_transaction(self, transaction):
		return self.add_transaction_to_pool(transaction)


	async def _cache_transaction(self, transaction):
		pass # no need to do anything, transaction is already "cached" here
