#!/usr/bin/env python3

#from random import random
from functools import reduce
from collections import defaultdict
from collections import Counter
import ast

import operator
#import numpy as np

import glob
import os
import json

import matplotlib.pyplot as plt
from matplotlib.ticker import MaxNLocator
import seaborn as sns

from statistics import mean
import yaml


#nodes-query -> number of creators
#blockchain key unique???
EXPORT_PATH = "./run/"


file_list = glob.glob(os.path.join(EXPORT_PATH, "allStats", "*.json"))
print(os.path.join(EXPORT_PATH, "allStats", "*.json"))
print("fetch",len(file_list),"files")
stats = []
for file in file_list:
	with open(file,"r") as f:
		stats.append(json.loads(f.read()))

print("cleaning up")
pdf_files = glob.glob(os.path.join(EXPORT_PATH, "*.pdf"))
for file in pdf_files:
	os.remove(file)

slow_multiplier = 1
with open("./data/config.yml", "r") as yamlfile:
	cfg = yaml.load(yamlfile, Loader=yaml.FullLoader)
	slow_multiplier = cfg["SLOW_MULTIPLIER"]


try:
	blockchainMax_keys =[node_stats["blockchain_keys"] for node_stats in stats if "blockchain_keys" in node_stats]
	blockchainMax_keys = max(blockchainMax_keys, key=len)
	blockchainMax_keys_unique = set(blockchainMax_keys)
except: # IndexError:
	blockchainMax_keys = []
	blockchainMax_keys_unique = []

totalPropagatedTx = sum(node_stats["propagated_transaction"] for node_stats in stats if "propagated_transaction" in node_stats)
routerPropagatedTx = [node_stats["tx_propagated"] for node_stats in stats if "tx_propagated" in node_stats]

print("--- other stats:")
#print("avg number of keys stored per node =", reduce(lambda x,y: (x+y["keys"]) if "keys" in y else x, stats, 0) / len(stats))
otherStats = f"""number of TX propagated by all Creators = {totalPropagatedTx}
number of TX propagated by each Routers (all equal: {all(routerPropagatedTx)}) = {routerPropagatedTx[0]}
number of unique keys on the longest blockchain = {len(blockchainMax_keys_unique)}
number of propagated keys on the longest blockchain= {len(blockchainMax_keys)}"""
print(otherStats)


#print("number of nodes who replied to statistics query =", len(stats))

print("--- raw stats (to file):")
with open(EXPORT_PATH + "stats.txt","w") as f:
	print(otherStats, file=f)





'''======================================================


Number of Storer with a certain amount of keys


======================================================'''
plt.rc('axes', axisbelow=True)

print("-- preparing plot for: keys")
hist_data = [node_stats["keys"] for node_stats in stats if "keys" in node_stats]
occ = Counter(hist_data)
x = list(occ)
y = list(occ.values())
fig = plt.figure()
plt.title("Number of Storers with a certain amount of keys")
plt.xlabel("amount of keys")
plt.ylabel("amount of Storer")
plt.plot(x,y,'o',linestyle = 'None')
#sns.histplot(hist_data, bins=50 ,kde=True)
plt.grid(True)
fig.savefig("%skeys.pdf" % EXPORT_PATH, bbox_inches="tight")



'''======================================================


Number of Creator with a certain amount of queries


======================================================'''
print("-- preparing plot for: queries")
scatter_data = [node_stats["query"] for node_stats in stats if ("query" in node_stats)]
occ = Counter(scatter_data)
x = list(occ)
y = list(occ.values())
fig = plt.figure()
plt.title("Number of Creator with a certain amount of queries")
plt.xlabel("amount of queries")
plt.ylabel("amount of Creator")
plt.plot(x,y,'o',linestyle = 'None')
plt.grid(True)
fig.savefig("%squeries.pdf" % EXPORT_PATH, bbox_inches="tight")



'''======================================================


Number of replies per Storer


======================================================'''
print("-- preparing plot for: replies")
scatter_data = [node_stats["reply"] for node_stats in stats if ("reply" in node_stats)]
occ = Counter(scatter_data)
x = list(occ)
y = list(occ.values())
fig = plt.figure()
plt.title("Number of replies per Storer")
plt.xlabel("amount of replies")
plt.ylabel("amount of Storer")
plt.plot(x,y,'o',linestyle = 'None')
plt.grid(True)
fig.savefig("%sreplies.pdf" % EXPORT_PATH, bbox_inches="tight")


'''======================================================


Length of the routing table per node


======================================================'''
print("-- preparing plot for: known_nodes")
scatter_data = [node_stats["known_nodes"] for node_stats in stats if ("known_nodes" in node_stats and "RouterNode" in str(node_stats["role"]))]
occ = Counter(scatter_data)
x = list(occ)
y = list(occ.values())
fig = plt.figure()
plt.title("Length of the routing table of Routers")
plt.xlabel("length of the routing table")
plt.ylabel("amount of nodes")
sns.histplot(scatter_data,kde=True)
plt.grid(True)
fig.savefig("%sknown_nodes.pdf" % EXPORT_PATH, bbox_inches="tight")



'''======================================================


Number of  blocks per blockchain node


======================================================'''
print("-- preparing plot for: blocks")
scatter_data = [node_stats["blocks"] for node_stats in stats if ("blocks" in node_stats)]
occ = Counter(scatter_data)
x = list(occ)
y = list(occ.values())
fig = plt.figure()
plt.title("Number of  blocks per blockchain node")
plt.xlabel("amount of blocks")
plt.ylabel("amount of blockchain nodes")
plt.plot(x,y,'o',linestyle = 'None')
plt.grid(True)
fig.savefig("%sblocks.pdf" % EXPORT_PATH, bbox_inches="tight")



'''======================================================


Number of Storer in each kademlia node


======================================================'''
print("-- preparing plot for: known_Storer")
scatter_data = [node_stats["known_Storer"] for node_stats in stats if ("known_Storer" in node_stats and "Storer" in str(node_stats["role"]))]
occ = Counter(scatter_data)
x = list(occ)
y = list(occ.values())
fig = plt.figure()
plt.title("Number of Storer in each kademlia node (Storer)")
plt.xlabel("amount of Storer")
plt.ylabel("amount of kademlia nodes")
plt.plot(x,y,'o',linestyle = 'None')
#sns.histplot(scatter_data,kde=True)
plt.grid(True)
fig.savefig("%sknown_Storer.pdf" % EXPORT_PATH, bbox_inches="tight")



'''======================================================


Kademlia Buckets Stats

======================================================'''
print("-- preparing plot for: Storer_buckets")
#buckets_fill_status
data = [node_stats["buckets_fill_status"] for node_stats in stats if ("buckets_fill_status" in node_stats and "Storer" in str(node_stats["role"]))]

l = [[len(e) for e in d] for d in data]
max_len = max(len(sublist) for sublist in l)


averages = [mean([sublist[i] for sublist in l if i < len(sublist)]) for i in range(max_len)]


fig = plt.figure()
ax = fig.gca()
ax.xaxis.set_major_locator(MaxNLocator(integer=True))
plt.title("Mean of number of Storer in each buckets")
plt.xlabel("buckets number")
plt.ylabel("mean of storer nodes")
plt.plot(range(1, len(averages) + 1), averages,'o',linestyle = 'None')

plt.grid(True)
fig.savefig("%sbuckets_fill.pdf" % EXPORT_PATH, bbox_inches="tight")


'''======================================================


Avarage time in msec to execute a query


======================================================'''

print("-- preparing plot for: query_avg_time")
hist_data = [node_stats["query_avg_time"]/slow_multiplier for node_stats in stats if ("query_avg_time" in node_stats)]

#occ = Counter(hist_data)
#x = list(occ)
#y = list(occ.values())
fig = plt.figure()
plt.title("Avarage time in msec to execute a query")
plt.xlabel("time (ms)")
plt.ylabel("number of Creators")
#plt.hist(hist_data, bins=10,color='b')
sns.histplot(hist_data, bins=10 ,kde=True)

plt.grid(True)
fig.savefig(EXPORT_PATH + "query_avg_time.pdf", bbox_inches="tight")


'''======================================================


Keyspace against node_id space


======================================================'''
# fig = plt.figure()
# plt.title("Keyspace against node_id space")
# plt.xlabel("normalized id")

# print("-- preparing plot for: nodespace")

# hist_dataStorer = [float(int.from_bytes(ast.literal_eval(node_stats["nodeid"]), byteorder="big")) for node_stats in stats if ("nodeid" in node_stats and "Storer" in str(node_stats["role"]))] 

# hist_dataCreator = [float(int.from_bytes(ast.literal_eval(node_stats["nodeid"]), byteorder="big")) for node_stats in stats if ("nodeid" in node_stats and "Creator" in str(node_stats["role"]))] 


# plt.hist(hist_dataCreator, label="Creator", alpha=0.8, bins=1000, color='b')
# plt.hist(hist_dataStorer, label="Storer", alpha=1, bins=1000, color='r')
# plt.legend(loc='upper right')

# fig.savefig(EXPORT_PATH + "keyspace.pdf", bbox_inches="tight")





'''======================================================


Key replication


======================================================'''
fig = plt.figure()
plt.title("Key replication")
plt.xlabel("number of replicas")
plt.ylabel("number of keys")
print("-- preparing plot for: key_replication")
keys_dict = defaultdict(lambda: 0, map(lambda x: [x,0], blockchainMax_keys_unique))
for node_keys in (node_stats["actual_keys"] for node_stats in stats if "actual_keys" in node_stats):
	for key in node_keys:
		keys_dict[key] += 1
hist_data = keys_dict.values()
occ = Counter(hist_data)
x = list(occ)
y = list(occ.values())
plt.plot(x,y,'o',linestyle = 'None')
plt.grid(True)
fig.savefig(EXPORT_PATH + "key_replication.pdf", bbox_inches="tight")






'''======================================================


Proof depth


======================================================'''
fig = plt.figure()
plt.title("Proof depth")
plt.xlabel("block depth")
plt.ylabel("number of proofs")
markers = {"query":"$q$", "mining":"$m$"}
for name in ("query", "mining"):
	print("-- preparing plot for: %s_depth" % name)
	depth_dict = defaultdict(lambda: 0)
	for node_depths in (node_stats["%s_depth" % name] for node_stats in stats if ("%s_depth" % name) in node_stats):
		for depth in node_depths:
			depth_dict[depth] += node_depths[depth]
	scatter_data = reduce(operator.iconcat, ([d] * depth_dict[d] for d in depth_dict), [])
	occ = Counter(map(int,scatter_data))
	x = list(occ)
	y = list(occ.values())
	plt.plot(x,y,marker=markers[name],linestyle = 'None',label=("%s depth" % name))
#ax = fig.gca()
#ax.xaxis.set_major_locator(MaxNLocator(integer=True))
plt.legend(loc='upper right')
plt.grid(True)
fig.savefig(EXPORT_PATH + "proof_depth.pdf", bbox_inches="tight")





'''======================================================


Avarage time in msec to receive a block after its mining

======================================================'''


print("-- preparing plot for: blockchain_avg_delays")
hist_data = [node_stats["blockchain_avg_delays"]/slow_multiplier for node_stats in stats if "blockchain_avg_delays" in node_stats]
#occ = Counter(hist_data)
#x = list(occ)
#y = list(occ.values())
fig = plt.figure()
plt.title("Avarage time in msec to receive a block after its mining")
plt.xlabel("time (ms)")
plt.ylabel("number of blockchain node")
#plt.hist(hist_data, bins=10,color='b')
plt.grid(True)

sns.histplot(hist_data, bins=10 ,kde=True)

fig.savefig(EXPORT_PATH + "blockchain_avg_delays.pdf", bbox_inches="tight")


# '''======================================================


# delay time Plot in msec to receive a block after its mining

# ======================================================'''


# print("-- preparing plot for: blockchain_plot_delays")
# fig = plt.figure()
# plt.title("Plot time delay in msec to receive a block after its mining")
# plt.xlabel("block number")
# plt.ylabel("time (ms)")
# plt.grid(True)
# data = [node_stats["blockchain_avg_delays"]/slow_multiplier for node_stats in stats if "blockchain_avg_delays" in node_stats]
# for e in data:
# 	plt.plot(e)




# fig.savefig(EXPORT_PATH + "blockchain_plot_delays_block.pdf", bbox_inches="tight")
