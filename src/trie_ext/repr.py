from rlp.codec import encode_raw
from eth_hash.auto import keccak

from trie import HexaryTrie
from trie.constants import (
	BLANK_NODE,
	BLANK_NODE_HASH,
	NODE_TYPE_LEAF,
	NODE_TYPE_EXTENSION,
	NODE_TYPE_BRANCH,
)
from trie.utils.nodes import (
	get_node_type,
	extract_key,
	is_blank_node,
	decode_node,
)
from trie.validation import (
	validate_is_node,
)

# === utils ===
def extract_key_hex(node):
	return "".join(map(lambda x: hex(x)[2:], extract_key(node)))
# ~~~~~~~~~~~~~

# some own convenience stuff for representing a HexaryTrie in a "viewable" format

def view(tr, fmt="png"):
	try:
		from graphviz import Source
	except ImportError:
		print("> pip install graphviz")
		return
	if isinstance(tr, HexaryTrie):
		tr = map(decode_node, tr.db.values())
	dot = dottify(tr)
	Source(dot, format=fmt, directory="/tmp/").view()

def dottify(node_list,arrowColor='black', with_values=True):
	# dottify a list of nodes representing a trie or a proof
	out = "digraph trie_dump {\n"
	out += "node [shape=record];\n"
	out += _dottify(node_list,arrowColor, with_values)
	out += "}\n"
	return out


def _dottify(node_list,arrowColor, with_values):
	nodes        = {}
	hashed_nodes = set()
	edges        = []

	for node in node_list:
		node_type = get_node_type(node)
		node_id   = "_" + _get_node_hash(node).hex()
		node_hash = node_id[1:7]
		hashed_nodes.add(node_id)

		if node_type == NODE_TYPE_LEAF:
			nodes[node_id] = {"type": "L", "hash": node_hash, "key": extract_key_hex(node), "value": node[1].hex()}

		elif node_type == NODE_TYPE_EXTENSION:
			nodes[node_id] = {"type": "E", "hash": node_hash, "key": extract_key_hex(node), "value": ""}
			if isinstance(node[1], bytes):
				next_node_id = "_" + node[1].hex()
				hashed_nodes.add(next_node_id)
			else:
				next_node_id = "_" + _get_node_hash(node).hex()
			edges.append((node_id, next_node_id, ("",arrowColor)))

		elif node_type == NODE_TYPE_BRANCH:
			nodes[node_id] = {"type": "B", "hash": node_hash, "key": "", "value": node[16].hex()}
			for i in range(16):
				if node[i] != BLANK_NODE and node[i] != BLANK_NODE_HASH:
					if isinstance(node[i], bytes):
						next_node_id = "_" + node[i].hex()
						hashed_nodes.add(next_node_id)
					else:
						next_node_id = "_" + _get_node_hash(node[i]).hex()
					edges.append((node_id, next_node_id, (hex(i)[2:],arrowColor)))

	out = ""

	for node_id in nodes:
		is_hashed = node_id in hashed_nodes
		out += "{} [label=\"{{ {{ {} | {} }} | {{ {} | {} }} }}\" ];\n".format(node_id, nodes[node_id]["type"], nodes[node_id]["hash"] if is_hashed else "-", nodes[node_id]["key"], nodes[node_id]["value"] if with_values else "-")

	for (a, b, edge_options) in edges:
		if a in nodes and b in nodes:
			out += "{} -> {} [label=\"{}\",color=\"{}\"];\n".format(a, b, *edge_options)

	return out

def _get_node_hash(node):
	validate_is_node(node)
	if is_blank_node(node):
		return BLANK_NODE
	encoded_node = encode_raw(node)
	encoded_node_hash = keccak(encoded_node)
	return encoded_node_hash
