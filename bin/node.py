#!/usr/bin/env python3

from signal import signal, SIGUSR1, SIGUSR2, SIG_IGN
from logging.handlers import DatagramHandler
import litefull
import asyncio
import logging
import argparse
import sys

CONFIG_PATH = "../data/config.yml"
ROUTING_FILE = "../run/topology.yaml"

# Create logger
log = logging.getLogger(__name__)

# Add TRACE level
TRACE = 5
logging.addLevelName(TRACE, 'TRACE')

def trace(self, message, *args, **kws):
    self.log(TRACE, message, *args, **kws)
logging.Logger.trace = trace
setattr(logging, 'TRACE', TRACE)

class _TextHandler(DatagramHandler):
    def makePickle(self, record):
        return (self.format(record) + "\n").encode()

    def send(self, s):
        try:
            super().send(s)
        except FileNotFoundError:
            pass
            
    def close(self):
        """Ensure socket is properly closed"""
        try:
            super().close()
        except Exception:
            pass

def setup_logging():
    defaultLogLevel = logging.INFO
    
    # Create formatters once
    console_formatter = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')
    activity_formatter = logging.Formatter('%(asctime)s - %(message)s')
    
    # Console handler
    console_handler = logging.StreamHandler()
    console_handler.setFormatter(console_formatter)
    console_handler.setLevel(logging.DEBUG)
    
    # Activity log handler
    activity_handler = _TextHandler("../run/activity.log.sock", None)
    activity_handler.setFormatter(activity_formatter)
    activity_handler.setLevel(logging.INFO)
    
    # Configure all loggers
    loggers = {
        "kademlia_ext": logging.getLogger("kademlia_ext"),
        "litefull": logging.getLogger("litefull"),
        "rpcudp_ext": logging.getLogger("rpcudp_ext"),
        "trie_ext": logging.getLogger("trie_ext"),
        "asyncio": logging.getLogger("asyncio"),
        "main": log
    }
    
    for logger in loggers.values():
        logger.addHandler(console_handler)
        logger.addHandler(activity_handler)
        logger.setLevel(defaultLogLevel)
    
    return activity_handler

def main():
    # Parse arguments
    prs = argparse.ArgumentParser()
    prs.add_argument("--node-id", "-i", type=int, required=True)
    prs.add_argument("--role", "-r", required=True)
    prs.add_argument("--machines", "-m", type=int, required=True)
    opts = prs.parse_args()
    
    # Setup logging
    activity_handler = setup_logging()
    
    # Node setup
    node_classes = {
        "creator": litefull.Creator,
        "miner": litefull.Miner,
        "storer": litefull.Storer,
        "router": litefull.RouterNode
    }
    
    try:
        node = node_classes[opts.role](CONFIG_PATH, ROUTING_FILE, id=opts.node_id, machines=opts.machines)
    except KeyError:
        log.error(f"Invalid role: {opts.role}")
        return 1
    
    # Event loop setup
    loop = asyncio.get_event_loop()
    
    try:
        loop.run_until_complete(node.listen())
        loop.run_until_complete(node.bootstrap())
        
        # Register signals
        loop.add_signal_handler(SIGUSR1, lambda: log.debug("--- SIGUSR1 RECEIVED ---") or node.start_activity())
        loop.add_signal_handler(SIGUSR2, lambda: log.debug("--- SIGUSR2 RECEIVED ---") or node.stop_activity())
        log.debug("--- REGISTERED SIGNALS ---")
        
        loop.run_forever()
    except KeyboardInterrupt:
        log.debug("Shutting down gracefully...")
    except Exception as e:
        log.exception("Fatal error occurred: %s", e)
        return 1
    finally:
        loop.run_until_complete(node.stop())
        loop.stop()
        activity_handler.close()
        loop.close()
    
    return 0

if __name__ == "__main__":
    sys.exit(main())
