import logging

from .utils import flatten , tag

from trie_ext import TruncatableHexaryTrie
#from trie_ext.repr import dottify
from trie.exceptions import BadTrieProof

#from time import time
from hashlib import sha1
from operator import attrgetter, methodcaller
from datetime import datetime, timezone
from struct import pack

import umsgpack
log = logging.getLogger(__name__)  # pylint: disable=invalid-name


@umsgpack.ext_serializable(0x10)
class Proof:

	def __init__(self, block_id, block_hash, root_hash, proof_nodes):
		self.block_id = block_id
		self.block_hash = block_hash
		self.root_hash		 = root_hash
		self.proof_nodes	 = proof_nodes

	def packb(self):
		return umsgpack.packb(self.__dict__)

	def convert_to_hex(self,item):
		if isinstance(item, bytes):
			return item.hex()
		else:
			return [self.convert_to_hex(subitem) for subitem in item]

	@staticmethod
	def unpackb(data):
		d=umsgpack.unpackb(data)
		return Proof(*d.values())
	
	def __str__(self):
		return f"Proof({self.block_id=}, {self.block_hash.hex()=}, {self.root_hash.hex()=}\n{self.convert_to_hex(self.proof_nodes)=})"

	def __eq__(self, other):
		return isinstance(other, Proof) and self.block_hash == other.block_hash and self.block_id == other.block_id and self.root_hash == other.root_hash and self.proof_nodes == other.proof_nodes

	def __gt__(self, other):
		return self.block_id > other.block_id

	def __hash__(self):
		return hash((self.block_hash, self.block_id, self.root_hash,flatten(self.proof_nodes)))

class Blockchain:
	__slots__ = ("chain", "blockdelay", "to_validate", "last_block", "full_validation", "max_length")

	def __init__(self, max_length):
		self.chain		   = {} # block's hash → block
		self.blockdelay = {} # block's hash → delay from mining timestamp
		self.to_validate	 = {} # block's prev_hash → block # new blocks with no prev on chain
		self.full_validation = True
		self.max_length	 = max_length
		# initial dummy block
		b = Block(0,TruncatableHexaryTrie({}), (), None, datetime(2019, 3, 19, 12, 0, 0, tzinfo=timezone.utc))
		self.chain[b.root_hash] = b
		self.last_block = b

	async def __aiter__(self):
		for b in tuple(self.chain.values()):
			yield b

	def __contains__(self, block):
		return block in self.chain.values()

	@property
	def stats(self):
		stats = {}
		stats["blocks"]  = len(self.chain)
		#stats["pending"] = len(self.to_validate)
		return stats


	def _valid_proof(self, key, proof):
		try:
			#log.debug("Checking proof for key %s at root-hash %s Proof = %s", key.hex(), tag(proof.root_hash),proof)
			#log.debug("Checking proof for key %s at root-hash %s", key.hex(), tag(proof.root_hash))
			assert self.has_root(proof.block_hash, proof.root_hash)
			TruncatableHexaryTrie.get_from_proof(proof.root_hash, key, proof.proof_nodes)
			#log.debug("proof for key %s at root-hash %s is valid", key.hex(), tag(proof.root_hash))
			return True
		except AssertionError:
			log.debug("Could not find pi's root-hash %s in blockchain while checking proof for key %s", tag(proof.root_hash), tag(key))
			return False
		except (BadTrieProof, TypeError):
			log.debug("Invalid proof for key %s \nProof = %s", key.hex(), proof)
			return False

	def valid_proofs(self, keysValues, proofs):
		return all(self._valid_proof(kv[0],p) for kv,p in zip(keysValues,proofs))
	




	def has_transaction(self, transaction):
		for block in self.chain.values():
			if transaction in block.transactions:
				return True
		return False

	def get_prev_block(self, block):
		if block is None:
			return None
		return self.chain.get(block.prev_hash, None)


	def dump_chain(self):
		return tuple(self.chain.values()), self.last_block.root_hash


	def get_last_pi(self):
		return self.last_block.pi

	def has_root(self, block_hash, root_hash):
		b = self.chain.get(block_hash,None)
		if b:
			return b.pi.root_hash == root_hash
		return False



	def add_block_OLD(self, block):
		if block.root_hash in self.chain or block.prev_hash in self.to_validate:
			log.debug("not adding block %s to chain/to_validate because we already have it", tag(block))
			return False

		added = self.validate_block_OLD(block)
		if added:
			log.debug("added block %s to chain", tag(block))
			self.update_unverified_blocks_OLD()
		else:
			log.debug("not adding block %s to chain", tag(block))
		return added
	

	def validate_block_OLD(self, block):
		#t_start = time()
		prev = self.get_prev_block(block)
		if prev is None:
			log.error("not adding block %s to chain because prev %s is not present", tag(block), block.prev_hash)
			self.to_validate[block.prev_hash] = block
			return True
		verifier = prev.valid_next if self.full_validation else prev.consistent_next
		if not verifier(block):
			log.error("not adding block %s to chain because verifier fails", tag(block))
			verifier(block,True)
			return False
		#t_end = time()
		#log.debug("validated block %s, block INFO \n\t %s", tag(block) , block )
		self.chain[block.root_hash] = block
		self.last_block = block
		self.to_validate.pop(block.prev_hash,None)
		self.blockdelay[block.root_hash] = int((datetime.now(tz=timezone.utc) - block.timestamp).total_seconds() * 1000)
		return True



	def update_unverified_blocks_OLD(self):
		if self.last_block.root_hash in self.to_validate:
			if self.validate_block(self.to_validate[self.last_block.root_hash]):
				self.update_unverified_blocks_OLD()
	
	def add_block(self, block):
		if block.root_hash in self.chain or block.prev_hash in self.to_validate:
			log.debug("not adding block %s already handled", tag(block))
			return False
		
		#Orphan block
		if self.get_prev_block(block) is None:
			log.debug("not adding block %s to chain because we don't have the previous block", tag(block))
			self.to_validate[block.prev_hash] = block
			return False
		
		#try to validate and add the block
		if not self._validate_and_add(block):
			log.debug("Validation error for block %s", tag(block))
			return False
		
		log.debug("added block %s to chain", tag(block))
		self._update_unverified()
		return True

	def _validate_and_add(self, block) -> bool:
		prev = self.get_prev_block(block)

		verifier = prev.valid_next if self.full_validation else prev.consistent_next

		if not verifier(block):
			log.error("not adding block %s to chain because verifier fails", tag(block))
			verifier(block, True)  # verbose debug
			return False

		self.chain[block.root_hash] = block
		self.last_block = block
		self.to_validate.pop(block.prev_hash, None)
		self.blockdelay[block.root_hash] = int(
			(datetime.now(timezone.utc) - block.timestamp).total_seconds() * 1000
		)
		if len(self.chain) > self.max_length:
			self.chain.pop(next(iter(self.chain)))
		return True
	
	def _update_unverified(self):
		next_hash = self.last_block.root_hash
		while next_hash in self.to_validate:
			orphan = self.to_validate.pop(next_hash)
			if self._validate_and_add(orphan):
				next_hash = orphan.root_hash
			else:
				raise Exception("Orphan block %s not valid", tag(orphan)) 
				



	def create_block(self, pool_snapshot):
		#pool should be sorted
		tau = TruncatableHexaryTrie({})

		transactions, listProofs = zip(*pool_snapshot)
		involved_keys = [kv[0] for t in transactions for kv in t.key_value_Pairs]

		#log.warning("involved_keys: %s",involved_keys)

		proof_nodes = [tuple(el) for proofs in listProofs for p in proofs for el in p.proof_nodes]
		tau.merge(proof_nodes,self.last_block.pi.root_hash)

		# merge pi's
		block = self.last_block

		#Eseguo in merge partendo dal last_block fino alla fine o fino a quando non arrivo alla proof meno recente
		#listProofs era stato ordinato.
		while block is not None and block.id > min(listProofs[0], key=lambda x: x.block_id).block_id:
			tau.merge(block.pi)
			block = self.get_prev_block(block)


		tau.compactTrie(involved_keys)


		block = Block(self.last_block.id+1,tau, transactions, self.last_block.root_hash)

		#log.trace("Block %s tau root_hash %s pi root_hash %s ",tag(block), block.tau.root_hash.hex(), block.pi.root_hash.hex())
		return block

@umsgpack.ext_serializable(0x40)
class Block:
	__slots__ = ("id","tau", "transactions", "prev_hash","timestamp", "pi")

	def __init__(self, id, tau, transactions, prev_hash=None, timestamp=None):
		# """
		# 	@param tau: instance of TruncatableHexaryTrie representing the state before applying the transactions, truncated to the involved state-elements
		# 	@param transactions: iterable of tuple (key, value, timestamp) indicating updates
		# 	@param prev_hash: root_hash of the previous block
		# """
		self.id = id
		self.tau = tau
		self.transactions = sorted(transactions, key=attrgetter("timestamp"))
		self.timestamp = timestamp or datetime.now(tz=timezone.utc)
		self.prev_hash = prev_hash
		self.pi = self.create_pi()

	def __str__(self):
		return f"""Block {tag(self)}(
		{self.id=}
		{self.root_hash.hex()=}
		{self.tau.root_hash.hex()=}
		{self.prev_hash.hex()=}
		{self.timestamp=}
		{self.pi.root_hash.hex()=}
		)"""
	def __tag__(self):
		return self.root_hash

	@property
	def _transactions_root_hash(self):
		return sha1(b"".join(map(methodcaller("__tag__"), sorted(self.transactions, key=attrgetter("timestamp"))))).digest()


	# umsgpack
	def packb(self):
		return umsgpack.packb(self.__dict__)

	@staticmethod
	def unpackb(data):
		d=umsgpack.unpackb(data)
		return Block(*d.values())

	# block api

	def __contains__(self, transaction):
		return transaction in self.transactions

	def __eq__(self, other):
		return self.root_hash == other.root_hash

	def __gt__(self, other):
		return self.timestamp > other.timestamp and self.id > other.id

	def __hash__(self):
		return hash((self.id, self.tau.root_hash, self.pi.root_hash, self.prev_hash, self.timestamp))

	def consistent_next(self, next_block, debug=False):
		if debug:
			log.error("next_block.id == (self.id + 1) --> %s == %s",next_block.id ,(self.id + 1))
			log.error("next_block.timestamp > self.timestamp --> %s == %s",next_block.timestamp , self.timestamp)
			log.error("next_block.prev_hash == self.root_hash --> %s == %s", next_block.prev_hash.hex(), self.root_hash.hex())
		return (
			next_block.id == (self.id + 1) and
			next_block.timestamp > self.timestamp and
			next_block.prev_hash == self.root_hash
		)

	def valid_next(self, next_block, debug=False):
		if debug:
			self.consistent_next(next_block,True)
			#log.error("next_block.tau.root_hash == self.pi.root_hash --> %s == %s", next_block.tau.root_hash.hex(), self.pi.root_hash.hex())

		return (
			self.consistent_next(next_block) and
			next_block.tau.root_hash == self.pi.root_hash
		)

	@property
	def root_hash(self):
		return sha1(pack("i",self.id)+self.tau.root_hash + self._transactions_root_hash + (self.prev_hash or b"") + pack("d", self.timestamp.timestamp())).digest()


	def create_pi(self):
		#log.error("Pi cration tau root_hash %s",self.tau.root_hash.hex())
		with self.tau.at_root(self.tau.root_hash) as pi:
			for kvList, _ in self.transactions:
				for k, v in kvList:
					pi.set(k,v)
			#log.warning("PI root_hash %s",dottify(pi.dump()))
			return pi

@umsgpack.ext_serializable(0x20)
class Transaction:

	def __init__(self, key_value_Pairs, timestamp=None):
		self.key_value_Pairs = key_value_Pairs
		self.timestamp = timestamp or datetime.now(tz=timezone.utc)

	def __iter__(self):
		return iter((self.key_value_Pairs, self.timestamp))

	def __tag__(self):
		return sha1(b''.join([b''.join(item) for item in self.key_value_Pairs]) + pack("d", self.timestamp.timestamp())).digest()

	def __repr__(self):
		return f"Transaction({self.key_value_Pairs}, {repr(self.timestamp)})"

	def __eq__(self, other):
		return self.key_value_Pairs == other.key_value_Pairs and self.timestamp == other.timestamp

	def __gt__(self, other):
		return self.timestamp > other.timestamp

	def __hash__(self):
		return hash((b''.join([b''.join(item) for item in self.key_value_Pairs]), self.timestamp))

	# umsgpack
	def packb(self):
		return umsgpack.packb(self.__dict__)

	@staticmethod
	def unpackb(data):
		d=umsgpack.unpackb(data)
		if "key_value_Pairs" in d:
			d["key_value_Pairs"] = [tuple(item) for item in d["key_value_Pairs"]]
		return Transaction(**d)

@umsgpack.ext_serializable(0x30)
class ProvenTransaction:

	def __init__(self, t, p):
		self.transaction = t
		self.proofs = p

	def __tag__(self):
		return self.transaction.__tag__()

	def __repr__(self):
		return f"ProvenTransaction({repr(self.transaction)}, {repr(self.proofs)})"

	def __iter__(self):
		return iter((self.transaction, self.proofs))

	def __hash__(self):
		return hash(self.transaction)

	def __eq__(self, other):
		return self.transaction == other.transaction

	def __gt__(self, other):
		return min(self.proofs, key=lambda x: x.block_id).block_id > min(other.proofs, key=lambda x: x.block_id).block_id

		# umsgpack
	def packb(self):
		return umsgpack.packb(self.__dict__)

	@staticmethod
	def unpackb(data):
		d=umsgpack.unpackb(data)
		return ProvenTransaction(*d.values())
