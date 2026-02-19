# -- DEFINITIONS --


s:=$(shell awk '$$1 ~ /singleRole/ {print $$2}' data/config.yml)
d:=$(shell awk '$$1 ~ /doubleRole/ {print $$2}' data/config.yml)
t:=$(shell awk '$$1 ~ /tripleRole/ {print $$2}' data/config.yml)

slow_multiplier := $(shell awk '$$1 ~ /SLOW_MULTIPLIER/ {print $$2}' data/config.yml)

routers := $$(($s*3+$d*3+$t))
singleRole := $$(($s+$d*2+$t))


node_count		   := $(shell expr $(routers) + $(singleRole) \* 3)

vnetname		   := lite-full_net

subnet8		   := 10

machine_name_pfx   := node
docker_image_name  := lite-full-kad-image


PARALLEL_JOBS := 30




# functions and macros

net_exists		= test -n "$$(docker network ls --format '{{.Name}}' -f 'name=$(1)')"
machine_exists	= test -n "$$(docker ps -a --format '{{.Names}}' -f 'name=$(1)')"
all_machines_nms  := $(shell docker ps -a --format="{{.Names}}")
up_mach           := $(shell docker ps --format="{{.Names}}")
up_mach_noCR	  := $(shell docker ps --format="{{.Names}}\t{{.Command}}" --no-trunc  | grep -v 'creator' | awk '{print $$1}')
up_mach_CR		  := $(shell docker ps --format="{{.Names}}\t{{.Command}}" --no-trunc  | grep 'creator' | awk '{print $$1}')
up_mach_MR		  := $(shell docker ps --format="{{.Names}}\t{{.Command}}" --no-trunc  | grep 'miner' | awk '{print $$1}')
up_mach_ST		  := $(shell docker ps --format="{{.Names}}\t{{.Command}}" --no-trunc  | grep 'storer' | awk '{print $$1}')
up_mach_R		  := $(shell docker ps --format="{{.Names}}\t{{.Command}}" --no-trunc  | grep 'router' | awk '{print $$1}')

fail_machines_nms = docker ps -a -f "status=exited" --format="{{.Names}}" | grep -x '$(machine_name_pfx)_.*'
run_machines_nms  = docker ps --format="{{.Names}}" | grep -x '$(machine_name_pfx)_.*'

params:
	echo slow_multiplier: $(slow_multiplier)
	echo single: $s
	echo double: $d
	echo triple: $t
	echo routers: $(routers)
	echo singleRole: $(singleRole)
	echo node_count: $(node_count)

define id2ip_addr
	python3 << EOF
	ipAddr =list()
	ipAddr.append("$(subnet8)")
	ipAddr.append("1")
	ipAddr.append(str($(1)//100))
	ipAddr.append(str($(1)%100))
	print(".".join(ipAddr))
	EOF
endef

define up_commands
	if ! $(call machine_exists,$(machine_name)); then
		set -x
		docker run -dit --name $(machine_name) --network $(vnetname) \
		--mount "type=bind,source=$(CURDIR),target=/litefull,readonly" \
		--mount "type=bind,source=$(CURDIR)/run,target=/litefull/run" \
		--sysctl net.ipv4.neigh.eth0.base_reachable_time_ms=72000000 \
		--sysctl net.ipv4.neigh.eth0.mcast_solicit=0\
		--sysctl net.ipv4.neigh.eth0.app_solicit=1\
		--ip $(machine_addr) --cap-add=NET_ADMIN $(docker_image_name) ./node.py -r $(role)\
		-i $(node_id) -m $(singleRole) 
	else
		echo "machine $(machine_name) already exists, skipping..."
	fi
endef







define help_msg
-- AVAILABLE TARGETS --
clean			remove all files in run directory
cleanStats		remove all files in run/allStats directory
confNetBuffers	set and increase all network buffers
confSlow{X}		change config.yml and generate_rules.py to perform (delay * X)
down			stop and delete all nodes
help			print this message
image			build docker image
kill			terminate nodes
list_containers	list all docker containers
list_networks	list all docker networks
logs			start logging socket and echo received logs
ls				list containers and networks
network			create docker virtual network
restore			re-run exited nodes
slow			slow down network according to latencies from /data/latencies.gz
start			start activity of miners and creators
stats			get statistics of the network
stop			stop activity all activity/propagation
stopCreator		stop activity of creators (current gossiping won't be stopped)
teardown		stop and delete all nodes and delete virtual network
unslow			remove latencies 
up				create and start the specified number of nodes 
up_{X}{N}		create and start node with id N and role X (one of 'r', 'c', 'm' or 's')
endef


# -- TARGETS --

# die whenever a command exits with non-zero status
.SHELLFLAGS += -e
# suppress make command echoing (we're using -x where needed)
MAKEFLAGS   += -s

.ONESHELL:
.PHONY: boot clean cleanStats confNetBuffers confSlow% down help image kill list_containers list_networks logs ls network restore slow start stats stop stopCreator teardown unslow up up_%


clean:
	rm -rf run/*

cleanStats:
	rm -rf run/allStats/*

completeBoot:
ifeq ($(all_machines_nms),)
	echo "no machines to boot, skipping..."
else
	if [ -z "$(shell docker ps -a -f status=exited --format='{{.Names}}')" ]; then \
		sudo mkdir -p /var/run/netns; \
		sudo chown ${USER}:${USER} /var/run/netns; \
		python3 bin/completeBoot.py; \
		echo -en '\007'; \
	else \
		echo "some containers are exited, skipping..."; \
	fi
endif


confNetBuffers:
	sudo sysctl -w net.core.rmem_max=2147483647
	sudo sysctl -w net.core.rmem_default=2147483647
	sudo sysctl -w net.core.wmem_max=2147483647
	sudo sysctl -w net.core.wmem_default=2147483647
	sudo sysctl -w net.ipv4.tcp_rmem="10240 87380 16777216"
	sudo sysctl -w net.ipv4.tcp_wmem="10240 87380 16777216"
	sudo sysctl -w net.ipv4.neigh.default.gc_thresh1=200000
	sudo sysctl -w net.ipv4.neigh.default.gc_thresh2=200000
	sudo sysctl -w net.ipv4.neigh.default.gc_thresh3=200000




confSlow%:
	bt=$$((1 * $*))
	sed -i "s/^\([[:space:]]*block_time:[[:space:]]*\).*/\1$$bt/" data/config.yml
	sed -i "s/\(^SLOW_MULTIPLIER:\).*/\1 $*/" data/config.yml

down: unslow
ifeq ($(all_machines_nms),)
	echo "no machines to teardown, skipping..."
else
	@printf "%s\n" $(all_machines_nms) | xargs -P $(PARALLEL_JOBS) -n 1 docker rm -f
endif




help:
	echo "$(help_msg)"

image: Dockerfile
	set -x
	docker rmi -f $(docker_image_name)
	docker build -t $(docker_image_name) -f $< .



list_containers:
	set -x
	docker ps -a

list_networks:
	set -x
	docker network ls

logs:
	set -x
	rm -f run/activity.log
	socat UNIX-RECVFROM:run/activity.log.sock,fork - | tee -a run/activity.log

ls: list_containers list_networks

network:
	if ! $(call net_exists,$(vnetname)); then
		docker network create $(vnetname) --subnet $(subnet8).0.0.0/8
	else
		echo "network already exists, skipping..."
	fi

restore:
	if [ -n "$(shell $(fail_machines_nms))" ]; then
		set -x
		docker start $(shell $(fail_machines_nms))
	else
		echo "no failed machines found, skipping..."
	fi

run:
	mkdir -p $@
	mkdir -p run/allStats



start:  
	set -x
	docker kill --signal=USR1 $(up_mach_R)
	sleep 2
	docker kill --signal=USR1 $(up_mach_ST)
	sleep 2
	docker kill --signal=USR1 $(up_mach_MR)
	sleep 2
	docker kill --signal=USR1 $(up_mach_CR)


stats:
	set -x
	mkdir -p run/allStats
	bin/plotter.py 

stop: 
	if [ -z "$(up_mach_noCR)" ]; then
		echo "no other machines to stop, skipping..."
	else
		set -x
		printf "%s\n" $(up_mach_noCR) | xargs -r -P $(PARALLEL_JOBS) -n 1 docker kill --signal=USR2;
		cp data/config.yml run/configUsed.yml
	fi

stopCreator:
	if [ -z "$(up_mach_CR)" ]; then
		echo "no creators to stop, skipping..."
	else
		set -x
		printf "%s\n" $(up_mach_CR) | xargs -r -P $(PARALLEL_JOBS) -n 1 docker kill --signal=USR2
	fi

teardown: down
	if $(call net_exists,$(vnetname)); then
		set -x
		docker network rm $(vnetname)
	else
		echo "network does not exist, skipping..."
	fi



unslow:
	sudo nft delete table latem 2> /dev/null && echo "deleted nft table 'latem'" || echo "nft table 'latem' is already deleted"
	bin/unload.sh
	
	
up: cleanStats \
$(foreach i,$(shell seq $(singleRole)),up_m$(i)) \
$(foreach i,$(shell seq $(routers)),up_r$(shell expr $(singleRole) + $(i)))	\
$(foreach i,$(shell seq $(singleRole)),up_s$(shell expr $(routers) + $(singleRole) + $(i))) \
$(foreach i,$(shell seq $(singleRole)),up_c$(shell expr $(routers) + $(singleRole) \* 2 + $(i)))
	echo -en '\007'



up_c%: network run 
	$(eval machine_name := $(machine_name_pfx)_$*)
	$(eval machine_addr := $(shell $(call id2ip_addr,$*)))
	$(eval node_id := $*)
	$(eval role := 'creator')
	$(call up_commands,$(dht_node_cmd))


up_m%: network run 
	$(eval machine_name := $(machine_name_pfx)_$*)	
	$(eval machine_addr := $(shell $(call id2ip_addr,$*)))
	$(eval node_id := $*)
	$(eval role := 'miner')
	$(call up_commands,$(dht_node_cmd))


up_r%: network run 
	$(eval machine_name := $(machine_name_pfx)_$*)
	$(eval machine_addr := $(shell $(call id2ip_addr,$*)))
	$(eval node_id := $*)
	$(eval role := 'router')
	$(call up_commands,$(dht_node_cmd))

up_s%: network run 
	$(eval machine_name := $(machine_name_pfx)_$*)
	$(eval machine_addr := $(shell $(call id2ip_addr,$*)))
	$(eval node_id := $*)
	$(eval role := 'storer')
	$(call up_commands,$(dht_node_cmd))

