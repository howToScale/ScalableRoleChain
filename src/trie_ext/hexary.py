
from trie import HexaryTrie
from trie_ext.repr import extract_key_hex


from trie.constants import (
	BLANK_NODE,
	NODE_TYPE_BLANK,
	NODE_TYPE_LEAF,
	NODE_TYPE_EXTENSION,
	NODE_TYPE_BRANCH,
)
from trie.exceptions import MissingTrieNode
from trie.utils.nibbles import bytes_to_nibbles
from trie.utils.nodes import get_node_type
from trie.validation import validate_is_bytes

import logging


# ~~~~~~~~~~~~~
log = logging.getLogger(__name__)
class TruncatableHexaryTrie(HexaryTrie): #It works only for LEAF > 32
	__slots__ = ["kept_keys"]

	def __init__(self, *args, **kwargs):
		super().__init__(*args, **kwargs)
		self.kept_keys = set()



	def can_query_keys(self, keys):
		# """ returns whether the enumerated `keys` are reachable leafs in this Trie """
		for key in keys:
			try:
				self.get_proof(key)
			except MissingTrieNode:
				return False
		return True


	def set(self,key,value):
		self.kept_keys.add(key)
		super().set(key,value)

	


	def merge(self, nodes, new_root_hash=None):
		
		# Merge the current Trie with the enumerated `nodes` or the Trie represented by `nodes`.
		# Optionally, set the root_hash to `new_root_hash`.
		
		if isinstance(nodes, type(self)):
			self.db.update(nodes.db)
		else:
			for node in nodes:
				if node:
					self._set_raw_node(node)

		if new_root_hash is not None:
			self.root_hash = new_root_hash

	def update_with(self, other_trie):
		
			# Merge the current Trie with `other_trie` and update the root_hash accordingly.
		
		self.merge(other_trie, new_root_hash=other_trie.root_hash)

	
	def compactTrie(self, involved_keys):
		oldnode = set(self.db.keys())
		#log.warning(self._dump_db())

		for key in involved_keys:
			p = self.get_proof(key)
			for usefullNode in p:
				k,_ = self._node_to_db_mapping(usefullNode) #if len(raw_node)<32 k is a list
				oldnode.discard(k)

		for node in oldnode:
			del self.db[node]
		self.kept_keys = involved_keys
		#log.warning("After compact")
		#log.warning(self._dump_db())



	def thrifty_compactTrie(self,kad_Node_Auth):
		oldnode = set(self.db.keys())

		root_node = self.get_node(self.root_hash)
		keepNode = {self.root_hash}.union(self._thrifty_keep_node(root_node, kad_Node_Auth, ""))

		for node in list(oldnode - keepNode):
			del self.db[node]


			

	
	def _thrifty_keep_node(self,node, kad_Node_Auth, node_path):
		node_type = get_node_type(node)
		if node_type in {NODE_TYPE_LEAF, NODE_TYPE_EXTENSION}:
			return self._thrifty_keep_kv_node(node,kad_Node_Auth, node_path)
		elif node_type == NODE_TYPE_BRANCH:
			return self._thrifty_keep_branch_node(node,kad_Node_Auth, node_path)
		else:
			return set()


	def _thrifty_keep_kv_node(self,node, kad_Node_Auth, node_path):
		k,_ = self._node_to_db_mapping(node)
		node_type = get_node_type(node)
		tmpset = {k}
		if node_type == NODE_TYPE_EXTENSION:
			node_full_path = node_path+extract_key_hex(node)
			minimal_key_hex = node_full_path+kad_Node_Auth.node.id.hex()[len(node_full_path):]
			if node[1] in self.db and kad_Node_Auth.is_near_to(bytes.fromhex(minimal_key_hex)):
				sub_node = self.get_node(node[1])
				tmpset |= self._thrifty_keep_node(sub_node, kad_Node_Auth, node_full_path)
		return tmpset


	def _thrifty_keep_branch_node(self,node, kad_Node_Auth, node_path):
		k,_ = self._node_to_db_mapping(node)
		tmpset = {k}
		for i in range(16):
				if node[i] != BLANK_NODE and node[i] in self.db:
					node_full_path = node_path+hex(i)[2:]
					minimal_key_hex = node_full_path+kad_Node_Auth.node.id.hex()[len(node_full_path):]
					if kad_Node_Auth.is_near_to(bytes.fromhex(minimal_key_hex)):
						sub_node = self.get_node(node[i])
						tmpset |= self._thrifty_keep_node(sub_node, kad_Node_Auth, node_full_path)
		return tmpset



	# === PATCHED API ===

	#Verificare perche' patched
	# def get_proof(self, key):
	# 	validate_is_bytes(key)
	# 	trie_key = bytes_to_nibbles(key)
	# 	try:
	# 		node = self.get_node(self.root_hash)
	# 		return self._get_proof(node, trie_key)
	# 	except KeyError as exc:
	# 		self._raise_missing_node(exc, key)

	

	# === DUMPING ===

	def dump(self, db=False, with_root=False):
		if db:
			ret = self._dump_db()
		else:
			ret = self._dump_trie(self.root_node.raw)
		return (self.root_hash, ret) if with_root else ret


	def _dump_trie(self, node):
		node_type = get_node_type(node)

		if node_type == NODE_TYPE_BLANK:
			return ()

		elif node_type == NODE_TYPE_LEAF:
			return (node,)

		elif node_type == NODE_TYPE_EXTENSION:
			try:
				next_node = self.get_node(node[1])
			except KeyError:
				next_node = BLANK_NODE
			return (node,) + self._dump_trie(next_node)

		elif node_type == NODE_TYPE_BRANCH:
			out = (node,)
			for i in range(16):
				try:
					next_node = self.get_node(node[i])
				except KeyError:
					next_node = BLANK_NODE
				out += self._dump_trie(next_node)
			return out

	def _dump_db(self):
		out = list()
		for key in self.db:
			out.append(self.get_node(key))
		return tuple(out)

