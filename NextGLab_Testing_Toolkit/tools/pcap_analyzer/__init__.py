"""NextG Lab PCAP analyzer — process/merge PCAPs into Val JSON windows.

Adapted from PCAP_Analyzer/packet_capture.py for agent + API use.
"""

from .packet_capture import PacketCapture, process_pcaps

__all__ = ["PacketCapture", "process_pcaps"]
