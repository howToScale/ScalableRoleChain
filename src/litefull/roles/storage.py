import logging


from kademlia.storage import IStorage
from kademlia.node import Node
from trie_ext import TruncatableHexaryTrie
from trie_ext.repr import dottify
from trie.exceptions import MissingTrieNode



from .overlayNode import OverlayNode
from ..blockchain import Proof
#from ..utils import  tag





log = logging.getLogger(__name__)  # pylint: disable=invalid-name

class Storer(OverlayNode):
	#__slots__ = ("kupdatelock")

	def __init__(self, configFilePath, topologyFilePath, id=None, machines=0):
		super().__init__(configFilePath, topologyFilePath, id)
		self.storage = KademliaStorage(self)
		self.blockchain.full_validation = False
		

	@property
	def stats(self):
		stats = super().stats
		stats.update(self.storage.stats)
		return stats

	# ==== MAIN API ====

	def add_block(self, block):
		added = self.blockchain.add_block(block)
		if added:
			#log.debug("Storer Added block: %s", block)
			trie = self.blockchain.get_last_pi()
			self.storage.update(trie)
		return added

	def is_near_to(self, key):
		
		# simile a set_digest in network kad
		# Non eseguo il crawl dei vicini
	
		#log.info("Checking if this node is near to key %s", key)
		#magnitude = 5
		node = Node(key)
		nearest = self.protocol.router.find_neighbors(node)
		if not nearest or len(nearest) < self.protocol.router.ksize:
			return True

		biggest =  nearest[self.protocol.router.ksize-1].distance_to(node)
		return self.node.distance_to(node) < biggest




IStorage.__slots__ = () # slots chain to have slots to begin with

class KademliaStorage(IStorage):
	__slots__ = ("reference_node", "trie")#, "trie_lock")

	def __init__(self, reference_node):
		self.reference_node = reference_node
		self.trie = TruncatableHexaryTrie(db={})
		#self.trie_lock = asyncio.Lock()


	@property
	def stats(self):
		stats = {}
		stats["actual_keys"] = list(map(lambda x: x.hex(), self.trie.kept_keys))
		stats["keys"] = len(stats["actual_keys"])
		stats["maxdist"], stats["mindist"], stats["avgdist"] = self._compute_dist_stats()
		return stats

	@property
	def root_hash(self):
		return self.trie.root_hash

	def __getitem__(self, key):
		try:
			if self.reference_node.is_near_to(key):
				#log.warning("Near to key %s",key.hex())
				block=self.reference_node.blockchain.last_block
				#p = self.trie.get_proof(key)
				#log.debug("Send Proof for k = %s \nProofSTORAGE: %s",key.hex(), p)
				return Proof(block.id, block.root_hash, self.trie.root_hash, self.trie.get_proof(key))
			else:
				#log.warning("Not near to key %s",key.hex())
				return None
		except MissingTrieNode as exc:
			log.error("error MissingTrieNode")
			log.debug(exc)
			log.debug('----dump------')
			log.debug(dottify(self.trie.dump(db=True)))
			log.debug('----end------')

			return None

	def __setitem__(self, key, data):
		raise NotImplementedError("Kademlia way of storing is not used. Only the whole trie can be updated")

	def __iter__(self):
		keys = set(self.trie.kept_keys)
		for cur_key in keys:
			yield (cur_key, self[cur_key])

	def dump_trie(self,color='black'):
		return dottify(self.trie.dump(),color)#db=True))

	def get(self, key, default=None):
		try:
			return self[key]
		except KeyError:
			return default

	def get_root_hash(self):
		return self.trie.root_hash

	def insert(self, pairs):
		for (k,v) in pairs:
			self.trie.set(k, v)

	def update(self, new_trie):
		keys = self.filter_keep_keys(new_trie.kept_keys)
		#log.warning("update my trie with %s",new_trie.root_hash.hex())
		#log.warning("my trie root %s", self.trie.root_hash.hex())
		#log.warning(self.trie.dump(db=True))
		#log.warning("new trie DUMP %s", dottify(new_trie.dump(),'black'))

		#log.warning(self.dump_trie())
		#log.warning("trie_keys %s",new_trie.kept_keys)
		#for k in new_trie.kept_keys:
		#	log.warning("t[bytes.fromhex('%s')] = bytes.fromhex('%s')",k.hex(),new_trie.get(k).hex())
		#	self.trie.set(k, new_trie.get(k))
		
		new_trie.thrifty_compactTrie(self.reference_node)
		self.trie.update_with(new_trie)
		self.trie.kept_keys |= keys 
		

		#log.warning("my NEW trie root %s", self.trie.root_hash.hex())
		
		#log.warning(self.dump_trie())
		#for k in keys:
		#	log.warning("ASK for key %s\nProof:\n%s",k.hex(),self.trie.get_proof(k))
		#log.warning("DB: %s",self.trie.dump(db=True))

		
		#log.warning(dottify(self.trie.dump()))



	def filter_keep_keys(self, keys):
		# """
		# 	given a set of `keys`, returns the filtered keys for which this storer is authority.
		# """
		filtered = set(filter(self.reference_node.is_near_to, keys))
		return filtered

	def _compute_dist_stats(self):
		maxdist = 0
		mindist = float("inf")
		avgdist = 0
		count = 0
		for key in self.trie.kept_keys:
			count += 1
			dist = self.reference_node.node.distance_to(Node(key))
			if dist > maxdist:
				maxdist = dist
			if dist < mindist:
				mindist = dist
			avgdist += dist
		if count > 0:
			avgdist /= count

		return (maxdist, mindist, avgdist)


	def iter_older_than(self, seconds_old):
		return ()
