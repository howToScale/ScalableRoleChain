#!/usr/bin/env python3

import os
import shutil
import json
import time
import yaml
import random
import logging
from re import search, sub, findall, match
from sys import exit
from subprocess import run, PIPE, Popen, DEVNULL
from concurrent.futures import ProcessPoolExecutor, as_completed, ThreadPoolExecutor

from collections import defaultdict
from itertools import islice, groupby
from pathlib import Path
from multiprocessing import Pool, Lock
from operator import itemgetter
import networkx as nx
from tqdm import tqdm

try:
	import powerlaw
except ImportError:
	print("Warning: powerlaw package not found. Install with: pip install powerlaw")
try:
	import docker
except ImportError:
	print("Warning: docker package not found. Install with: pip install docker")
from scipy.optimize import differential_evolution
from fileinput import FileInput
from numpy import loadtxt, sqrt, ceil, array, mean
import logging

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# Constants
BOOTSTATS_PATH = "run/bootStats.txt"
NFT_FILE_PATH = "run/nft_dir"
NFT_FILE_PREFIX = NFT_FILE_PATH+"/nft_"
ROUTING_FILE = "run/topology.yaml"
ARPD_FILE_PATH = "run/arpd.d"
TCP_RTO_FILE = "bin/tcp-rto.c"
MATRIX_PATH = "data/latencies.gz"
BUCKET_SIZE = 10  # buckets are rounded each X milliseconds

# Global variables
buckets = {}
n_qdisc = 0

def load_config():
	"""Load configuration from YAML file"""
	with open("data/config.yml", "r") as yamlfile:
		return yaml.load(yamlfile, Loader=yaml.FullLoader)


def worker(args):
	p_best, q_best, xmin, desired_gamma, n_nodes = args
	G = nx.extended_barabasi_albert_graph(n_nodes, xmin, p_best, q_best)
	if not nx.is_connected(G):
		return None
	degrees = array([deg for _, deg in G.degree()])
	try:
		fit = powerlaw.Fit(degrees, xmin=xmin, verbose=False)
		gamma = fit.power_law.alpha
		diff = abs(gamma - desired_gamma)
		return diff, G, gamma
	except Exception:
		return None

def generate_p2p_network(dataConf, type2machine, bootStatsInfo):
	"""Generate P2P network graph using Barabási-Albert model"""
	p_best, q_best = 0.33, 0.05  # Optimal parameters found empirically
	
	n_nodes = len(type2machine["router"])
	xmin = dataConf["network"]["routing_table_starting_size"]
	desired_gamma = dataConf["network"]["desired_gamma"]
	
	args = [(p_best, q_best, xmin, desired_gamma, n_nodes)] * dataConf["network"]["n_trials_final_bar_alb"]
	
	best_diff = float('inf')
	best_G = None
	best_gamma = None
	
	with ProcessPoolExecutor() as executor:
		futures = [executor.submit(worker, arg) for arg in args]
		for fut in as_completed(futures):
			result = fut.result()
			if result is None:
				continue
			diff, G, gamma = result
			logger.info(f"Gamma = {gamma:.2f}, diff = {diff:.2f}")
			if diff < best_diff:
				best_diff = diff
				best_G = G
				best_gamma = gamma
	s =f"Best gamma = {best_gamma:.2f} with diff = {best_diff:.2f} Diametro grafo: {nx.diameter(best_G)}"
	logger.info(s)
	bootStatsInfo += s+"\n"
	return best_G, bootStatsInfo

def write_p2p_network(rf, graph, type2machine, randomRouters, dataConf):
	"""Write P2P network configuration to routing file"""
	count = 0
	routers_mapping_table = {}
	dictUnusedNodes = {
		0: list(type2machine["storer"]),  # Convert to list to allow removals
		1: list(type2machine["miner"]),
		2: list(type2machine["creator"])
	}
	
	rf.write("p2p_litefull:\n")
	for routerIndex, router_edges in graph.adjacency():
		routers_booters_indexes = list(router_edges.keys())
		routers = [randomRouters[i] for i in routers_booters_indexes]
		booters = []
		
		# Add triple role nodes
		if count < dataConf["topology"]["tripleRole"]:
			candidates = dictUnusedNodes[count % 3]
			if candidates:  # Check if we have candidates left
				node = random.choice(candidates)
				booters.append(node)
				candidates.remove(node)
		
		# Add double role nodes
		if count < (dataConf["topology"]["doubleRole"] * 3) + dataConf["topology"]["tripleRole"]:
			candidates = dictUnusedNodes[(count + 1) % 3]
			if candidates:
				node = random.choice(candidates)
				booters.append(node)
				candidates.remove(node)
		
		# Add single role nodes
		if count < (dataConf["topology"]["singleRole"] * 3) + (dataConf["topology"]["doubleRole"] * 3) + dataConf["topology"]["tripleRole"]:
			candidates = dictUnusedNodes[(count + 2) % 3]
			if candidates:
				node = random.choice(candidates)
				booters.append(node)
				candidates.remove(node)
		
		router_ip = randomRouters[routerIndex]['IP']
		routers_mapping_table[router_ip] = [b['IP'] for b in booters]
		
		rf.write(f"  '{router_ip}': {[r['IP'] for r in routers + booters]}\n")
		for b in booters:
			rf.write(f"  '{b['IP']}': ['{router_ip}']\n")
		
		count += 1
	
	return routers_mapping_table

def latency_to_mark(latency):
	"""Convert latency to mark number"""
	return list(buckets.keys()).index(latency) + 1

def setup_nft_rules(buckets, type2machine, routers_mapping_table, randomRouters):
	"""Setup NFT rules for traffic control"""
	if os.path.exists(NFT_FILE_PATH):
		shutil.rmtree(NFT_FILE_PATH)
	os.makedirs(NFT_FILE_PATH)
	
	run("sudo nft add table ip latem ; sudo nft add chain latem latem_chain { type filter hook forward priority 0 \; }", shell=True, check=True)
	
	number = 0
	nftf = open(NFT_FILE_PREFIX + "{}.txt".format(number), "a")
	nftf.write("#!/usr/sbin/nft -f\n")
	
	for latency in buckets.keys():
		nodes = set()
		mark = latency_to_mark(latency)
		
		for pair in buckets[latency]:
			ip_one = randomRouters[pair[0]]["IP"]
			ip_two = randomRouters[pair[1]]["IP"]
			nodes.add(f"{ip_one} . {ip_two}")
			nodes.add(f"{ip_two} . {ip_one}")
			for ip_one_mirror in routers_mapping_table.get(ip_one, []):
				for ip_two_mirror in routers_mapping_table.get(ip_two, []):
					nodes.add(f"{ip_one_mirror} . {ip_two_mirror}")
					nodes.add(f"{ip_two_mirror} . {ip_one_mirror}")
		
		nftf.write(f"add set latem nodes_{mark} {{ type ipv4_addr . ipv4_addr ; }}\n")
		iterall = iter(nodes)
		while True:
			some = list(islice(iterall, 1000))
			if not some:
				break
			set_elements = ', '.join(some)
			nftf.write(f"add element latem nodes_{mark} {{ {set_elements} }}\n")
			nftf.flush()
			if os.fstat(nftf.fileno()).st_size > 100000000:
				nftf.close()
				number += 1
				nftf = open(NFT_FILE_PREFIX + "{}.txt".format(number), "a")
				nftf.write("#!/usr/sbin/nft -f\n")
		nftf.write(f"add rule latem latem_chain ip saddr . ip daddr @nodes_{mark} meta mark set {mark}\n")
	
	nftf.close()
	
	for f in sorted(os.listdir(NFT_FILE_PATH)):
		run(f"sudo nft -f {NFT_FILE_PATH+'/'+ f}", shell=True, check=True)

def configure_tcp_rto(max_latency_ms):
	"""Configure TCP RTO parameters"""
	logger.info("Configuring TCP RTO")
	
	release = os.uname().release
	hz = 250
	
	# Get HZ from boot config
	with open(f"/boot/config-{release}", 'r') as bootConf:
		for line in bootConf:
			if 'CONFIG_HZ=' in line:
				hz = line[10:-1]
	
	max_latency_sec_ub = int(ceil(max_latency_ms/1000))
	
	# Update TCP RTO file
	with FileInput(TCP_RTO_FILE, inplace=True) as file:
		for line in file:
			if 'const int timeout =' in line:
				print(sub(r"^ *const int timeout =.*", f"	const int timeout = {max_latency_sec_ub*2};", line), end='')
			elif 'const int hz =' in line:
				print(sub(r"^ *const int hz =.*", f"	const int hz = {hz};", line), end='')
			else:
				print(line, end='')
	
	# Reload kernel module
	run("./bin/unload.sh", shell=True, check=False)
	run("./bin/load.sh", shell=True, check=True)

def pgrep(pattern):
	"""Return a list with process IDs which matches the selection criteria"""
	args = ["pgrep", str(pattern)]
	out = os.popen(" ".join(args)).read().strip()
	return list(map(int, out.splitlines()))

def get_bridge_ifaces():
	"""Get bridge interfaces name"""
	return 'br-' + run('docker network ls --filter Name=lite-full_net --format {{.ID}}', 
					  shell=True, check=True, stdout=PIPE, text=True).stdout[:-1]

def setup_netns_dir():
	"""Setup network namespace directory"""
	Path("/var/run/netns").mkdir(exist_ok=True)

def create_machine_ns(machine):
	"""Create network namespace symlink for a machine"""
	ID = search('-i [^ ]*', machine).group()[3:]
	pid = pgrep(f"-f 'node.py .*-i {ID} '")[0]
	os.symlink(f"/proc/{pid}/ns/net", f"/var/run/netns/{ID}")
	while not os.path.islink(f"/var/run/netns/{ID}"):
		time.sleep(0.5)

def gather_container_info():
	"""Gather information about all containers"""
	logger.info("Loading container information")
	client = docker.from_env()
	machines = [elem['Command'] for elem in client.api.containers(trunc=True)]
	
	# Create network namespaces in parallel
	ts = time.time()
	with Pool(processes=os.cpu_count()) as p:
		p.map(create_machine_ns, machines)
	
	# Get network details
	detailsNodes = run("sudo ip --all netns exec ip a show eth0", shell=True, check=True, stdout=PIPE, text=True).stdout[:-1]
	m = run("ip a", shell=True, check=True, stdout=PIPE, text=True).stdout[:-1]
	detailsHostVeth = findall(r"veth.*@if[^:]*", m)
	
	# Clean up
	shutil.rmtree("/var/run/netns", ignore_errors=True)
	
	# Parse network details
	nodesName = [f'"Name": "node_{x[7:]}"' for x in findall(r"netns: [0-9]+", detailsNodes)]
	vethsIndexRAW = [x[:-6] for x in findall(r"[0-9]+: eth0", detailsNodes)]
	vethsRAW = [f'"Veth": "{match(r"[^@]*",v).group()}"' for i in vethsIndexRAW for v in detailsHostVeth if match(rf".*if{i}",v)]
	vethsIndexRAW = [f'"Index": {x}' for x in vethsIndexRAW]
	ipRAW = [f'"IP": "{x[5:]}"' for x in findall(r"inet[^/]*", detailsNodes)]
	macRAW = [f'"MAC": "{x[6:]}"' for x in findall(r"ether [^ ]*", detailsNodes)]
	
	detailsList = [json.loads("{"+", ".join(e)+"}") for e in zip(nodesName, vethsRAW, vethsIndexRAW, ipRAW, macRAW)]
	allMachineList = [(search(r'-r [^ ]*',m).group()[3:],v) for m in machines for v in detailsList if f"node_{search('-i [^ ]*',m).group()[3:]}" == v["Name"]]
	type2machine = dict((k, [v[1] for v in itr]) for k, itr in groupby(allMachineList, itemgetter(0)))
	
	tf = time.time()
	logger.info(f'Gathered info in {tf-ts:.2f} seconds')

	bootStatsInfo = f"""number of Machine: {len(machines)}
	Number of routers:	{len(type2machine['router'])}
	Number of storers:	{len(type2machine['storer'])}
	Number of creators:	{len(type2machine['creator'])}
	Number of miners:	{len(type2machine['miner'])}
	{"-"*30}
	"""
	
	return type2machine, bootStatsInfo

def setup_bridge_fdb(allMachine):
	"""Setup FDB bridge configuration for all machines"""
	logger.info("Setting up FDB configuration")
	ts = time.time()
	proc = []
	
	for c in allMachine:
		proc.append(Popen(f"sudo bridge fdb add {c['MAC']} dev {c['Veth']} master static", shell=True))
	
	for p in proc:
		p.wait()
	
	tf = time.time()
	# Fix terminal config
	os.system("stty sane")
	logger.info(f'FDB setup completed in {tf-ts:.2f} seconds')

def setup_routing_table(type2machine, bootStatsInfo):
	"""Setup routing table configuration"""
	logger.info("Setting up routing table")
	ts = time.time()
	
	dataConf = load_config()
	SLOW_MULTIPLIER = dataConf.get("SLOW_MULTIPLIER", 1.0)
	bootStatsInfo += f"\nSLOW_MULTIPLIER: {SLOW_MULTIPLIER}\n"
	
	# Create randomized node lists
	randomStorers = list(type2machine["storer"])
	random.shuffle(randomStorers)
	randomRouters = list(type2machine["router"])
	random.shuffle(randomRouters)
	randomMiners = list(type2machine["miner"])
	random.shuffle(randomMiners)
	randomCreators = list(type2machine["creator"])
	random.shuffle(randomCreators)
	
	# Setup routing file
	Path(ROUTING_FILE).unlink(missing_ok=True)
	with open(ROUTING_FILE, "a+") as rf:
		# Write kademlia section
		rf.write("kademlia:\n")
		for s in type2machine["storer"]:
			rf.write(f"  '{s['IP']}': {[d['IP'] for d in random.sample(type2machine['storer'], len(type2machine['storer'])) if d['IP'] != s['IP']]}\n")
		for c in type2machine["creator"]:
			rf.write(f"  '{c['IP']}': {[d['IP'] for d in random.sample(randomStorers, dataConf['kademlia']['initial_contacts_creator'])]}\n")
		
		# Generate and write P2P network
		best_graph, bootStatsInfo = generate_p2p_network(dataConf, type2machine, bootStatsInfo)
		
		if best_graph is None:
			logger.error("Failed to generate valid P2P network graph")
			exit(-1)
		
		routers_mapping_table = write_p2p_network(rf, best_graph, type2machine, randomRouters, dataConf)
	
	tf = time.time()
	logger.info(f'Routing table setup completed in {tf-ts:.2f} seconds')
	return bootStatsInfo, routers_mapping_table, randomRouters, SLOW_MULTIPLIER


def queuingdisciplines(machine):
	"""Return tc commands for a machine as a list of strings (no execution)"""
	veth = machine["Veth"]
	run(f"sudo ifconfig {veth} txqueuelen 5000", shell=True, check=True)
	cmds = [
		f"qdisc add dev {veth} root handle 1: htb default {n_qdisc+1}",
		f"class add dev {veth} parent 1: classid 1:{n_qdisc+1} htb rate 100mbit"
	]
	for latency in buckets.keys():
		mark = latency_to_mark(latency)
		hmark = hex(mark)[2:]
		cmds.append(f"class add dev {veth} parent 1: classid 1:{hmark} htb rate 100mbit")
		cmds.append(f"qdisc add dev {veth} parent 1:{hmark} handle 1{hmark}: netem delay {latency}ms")
		cmds.append(f"filter add dev {veth} protocol ip parent 1: prio 10 handle {mark} fw flowid 1:{hmark}")
	return cmds

def setup_slow_files(type2machine, routers_mapping_table, randomRouters, SLOW_MULTIPLIER, bootStatsInfo):
	"""Setup slow file configuration"""
	logger.info("Setting up slow files")
	ts = time.time()
	
	# Read latency matrix
	matrix = loadtxt(MATRIX_PATH, usecols=range(len(type2machine['router'])), max_rows=len(type2machine['router']))
	
	# Process buckets
	global buckets
	buckets = defaultdict(list)
	for i in range(len(type2machine['router'])):
		for j in range(i+1):
			q_delay = int((matrix[i][j] // BUCKET_SIZE * BUCKET_SIZE) * SLOW_MULTIPLIER)
			if q_delay > 0:
				buckets[q_delay].append((i,j))
	buckets = dict(sorted(buckets.items()))
	
	# Setup queuing disciplines using tc batch file
	global n_qdisc
	n_qdisc = len(buckets)
	all_machines = type2machine['router'] + type2machine['storer'] + type2machine['creator']
	tc_batch_path = "run/tc_batch_file"
	if os.path.exists(tc_batch_path):
		os.remove(tc_batch_path)
	with open(tc_batch_path, "w") as batchf, tqdm(total=len(all_machines), desc="Queuing disciplines", ncols=80) as pbar:
		for m in all_machines:
			cmds = queuingdisciplines(m)
			batchf.write("\n".join(cmds)+"\n")
			pbar.update(1)
	
	# Fix terminal config
	os.system("stty sane")
	
	# Run the batch file once
	run(f"sudo tc -batch {tc_batch_path}", shell=True, check=True)

	# Setup NFT rules
	setup_nft_rules(buckets, type2machine, routers_mapping_table, randomRouters)

	tf = time.time()
	logger.info(f'Slow files setup completed in {tf-ts:.2f} seconds')
	n_pairs = sum((len(b) for b in buckets.values()))
	max_latency_ms = list(buckets.keys())[-1]
	mean_latency_ms = mean([k for k in buckets.keys() for _ in buckets[k]])
	bootStatsInfo += f"""
	Number of qdisc: {n_qdisc}
	Max latency: {max_latency_ms} ms
	Mean latency: {mean_latency_ms} ms
	Number of pairs (unordered): {n_pairs}
	Avg number of pairs per qdisc: {n_pairs // n_qdisc}
	"""
	return max_latency_ms, bootStatsInfo

def wait_for_bootstrap_log(node_id, log_path="run/activity.log", timeout=700):
	"""Wait for a BOOTSTRAP_COMPLETE log line for the given node_id."""
	import time
	start_time = time.time()
	with open(log_path, "r") as f:
		f.seek(0, os.SEEK_END)  # Go to end of file
		while time.time() - start_time < timeout:
			line = f.readline()
			if not line:
				time.sleep(1)
				continue
			if f"BOOTSTRAP_COMPLETE node_id={node_id}" in line:
				# No per-node print here, progress bar will handle output
				return True
	logger.warning(f"Timeout waiting for node {node_id} bootstrap (log)")
	return False

def start_bootstrap(allMachine, max_parallel=20):
	"""Start bootstrap process for all machines in parallel, using log-based completion detection and tqdm progress bar"""
	logger.info(f"Starting bootstrap process (parallelism={max_parallel})")
	ts = time.time()
	total = len(allMachine)

	def bootstrap_one(c):
		node_id = c['Name'].split('_')[1]
		run(f"docker kill --signal=CONT {c['Name']}", shell=True, stdout=DEVNULL, stderr=DEVNULL)
		ok = wait_for_bootstrap_log(node_id)
		if not ok:
			logger.warning(f"Node {node_id} bootstrap may not have completed properly")
		return ok

	with ThreadPoolExecutor(max_workers=max_parallel) as executor, tqdm(total=total, desc="Bootstrapping nodes", ncols=80) as pbar:
		futures = [executor.submit(bootstrap_one, c) for c in allMachine]
		for f in as_completed(futures):
			pbar.update(1)
	tf = time.time()
	logger.info(f'Bootstrap completed in {tf-ts:.2f} seconds')

def main():
	"""Main orchestration function"""
	try:
		setup_netns_dir()
		
		# Gather container information
		type2machine, bootStatsInfo = gather_container_info()
		allMachine = sum(type2machine.values(), [])
		
		# Setup network components
		setup_bridge_fdb(allMachine)
		bootStatsInfo, routers_mapping_table, randomRouters, SLOW_MULTIPLIER = setup_routing_table(type2machine, bootStatsInfo)
		
		# Start bootstrap process with synchronization
		start_bootstrap(allMachine)
		
		# Setup slow files and NFT rules
		max_latency_ms, bootStatsInfo = setup_slow_files(type2machine, routers_mapping_table, randomRouters, SLOW_MULTIPLIER, bootStatsInfo)
		
		# Configure TCP RTO
		configure_tcp_rto(max_latency_ms)
		
		# Write final stats
		with open(BOOTSTATS_PATH, "w") as bf:
			bf.write(bootStatsInfo)
		
		logger.info("Setup completed successfully")
		
	except Exception as e:
		logger.error(f"Setup failed: {e}")
		exit(1)

if __name__ == "__main__":
	main()
