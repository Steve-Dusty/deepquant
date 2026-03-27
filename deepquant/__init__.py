"""Deep Quant - Autonomous Multi-Agent Trading Research Engine"""
__version__ = "0.1.0"

from deepquant.aerospike_store import AerospikeStore, HAS_AEROSPIKE

__all__ = ["AerospikeStore", "HAS_AEROSPIKE"]
