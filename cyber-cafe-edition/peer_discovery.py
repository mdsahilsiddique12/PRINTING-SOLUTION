"""
TrayBeam Zero-Internet Local Peer Discovery (UDP Broadcast Beacon)
- Broadcasts this PC's TrayBeam presence on the local Wi-Fi every 3 seconds.
- Discovers other laptops/PCs running TrayBeam on the same Wi-Fi for instant
  Cross-Connection / Reverse Remote Control (swap Laptop A ↔ Laptop B in 1 click).
"""

from __future__ import annotations

import json
import socket
import threading
import time
import uuid
from typing import Any, Callable

DISCOVERY_PORT = 45888
MAGIC = "TRAYBEAM_PEER_V1"


class PeerDiscovery:
    """Lightweight LAN-only UDP beacon & peer table."""

    def __init__(
        self,
        get_announce_info: Callable[[], dict[str, Any]],
        on_reverse_request: Callable[[dict[str, Any]], None] | None = None,
        on_clipboard_receive: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        self.node_id = uuid.uuid4().hex[:10]
        self.get_announce_info = get_announce_info
        self.on_reverse_request = on_reverse_request
        self.on_clipboard_receive = on_clipboard_receive
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._peers: dict[str, dict[str, Any]] = {}
        self._threads: list[threading.Thread] = []

    def start(self) -> None:
        if self._threads:
            return
        self._stop.clear()
        t_recv = threading.Thread(target=self._listen_loop, daemon=True)
        t_send = threading.Thread(target=self._broadcast_loop, daemon=True)
        self._threads = [t_recv, t_send]
        t_recv.start()
        t_send.start()

    def stop(self) -> None:
        self._stop.set()
        self._threads.clear()

    def list_peers(self) -> list[dict[str, Any]]:
        now = time.time()
        with self._lock:
            stale = [nid for nid, p in self._peers.items() if now - p["last_seen"] > 15]
            for nid in stale:
                self._peers.pop(nid, None)
            return sorted(self._peers.values(), key=lambda x: x["name"].lower())

    def send_clipboard_to_peer(self, target_ip: str, text: str, sender_name: str) -> bool:
        """Beam clipboard text directly to another TrayBeam PC over local Wi-Fi UDP."""
        payload = json.dumps(
            {
                "magic": MAGIC,
                "kind": "clipboard_push",
                "node_id": self.node_id,
                "sender_name": sender_name,
                "text": str(text)[:32000],
                "ts": time.time(),
            }
        ).encode("utf-8")
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.settimeout(1.0)
            sock.sendto(payload, (target_ip, DISCOVERY_PORT))
            sock.close()
            return True
        except OSError:
            return False

    def send_reverse_offer(self, target_ip: str, url: str, sender_name: str) -> bool:
        """Notify another TrayBeam laptop on the Wi-Fi to swap/open our control URL."""
        payload = json.dumps(
            {
                "magic": MAGIC,
                "kind": "reverse_offer",
                "node_id": self.node_id,
                "sender_name": sender_name,
                "url": url,
                "ts": time.time(),
            }
        ).encode("utf-8")
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.settimeout(1.0)
            sock.sendto(payload, (target_ip, DISCOVERY_PORT))
            sock.close()
            return True
        except OSError:
            return False

    def _broadcast_loop(self) -> None:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.settimeout(1.0)
        try:
            while not self._stop.is_set():
                try:
                    info = self.get_announce_info()
                    if info.get("active"):
                        msg = json.dumps(
                            {
                                "magic": MAGIC,
                                "kind": "announce",
                                "node_id": self.node_id,
                                "name": info.get("device_name", socket.gethostname()),
                                "port": info.get("port", 8443),
                                "https": bool(info.get("https", True)),
                                "url": info.get("url", ""),
                            }
                        ).encode("utf-8")
                        sock.sendto(msg, ("255.255.255.255", DISCOVERY_PORT))
                except OSError:
                    pass
                self._stop.wait(3.0)
        finally:
            sock.close()

    def _listen_loop(self) -> None:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind(("", DISCOVERY_PORT))
            sock.settimeout(1.0)
        except OSError:
            sock.close()
            return
        try:
            while not self._stop.is_set():
                try:
                    data, addr = sock.recvfrom(4096)
                except socket.timeout:
                    continue
                except OSError:
                    continue
                try:
                    msg = json.loads(data.decode("utf-8", errors="ignore"))
                except json.JSONDecodeError:
                    continue
                if msg.get("magic") != MAGIC or msg.get("node_id") == self.node_id:
                    continue

                sender_ip = addr[0]
                kind = msg.get("kind")
                if kind == "announce":
                    scheme = "https" if msg.get("https") else "http"
                    port = int(msg.get("port", 8443))
                    url = msg.get("url") or f"{scheme}://{sender_ip}:{port}"
                    with self._lock:
                        self._peers[msg["node_id"]] = {
                            "node_id": msg["node_id"],
                            "name": str(msg.get("name", sender_ip))[:40],
                            "ip": sender_ip,
                            "port": port,
                            "https": bool(msg.get("https")),
                            "url": url,
                            "last_seen": time.time(),
                        }
                elif kind == "clipboard_push" and self.on_clipboard_receive:
                    try:
                        self.on_clipboard_receive(
                            {
                                "sender_ip": sender_ip,
                                "sender_name": str(msg.get("sender_name", sender_ip))[:40],
                                "text": str(msg.get("text", ""))[:32000],
                                "ts": time.time(),
                            }
                        )
                    except Exception:
                        pass
                elif kind == "reverse_offer" and self.on_reverse_request:
                    try:
                        self.on_reverse_request(
                            {
                                "sender_ip": sender_ip,
                                "sender_name": str(msg.get("sender_name", sender_ip))[:40],
                                "url": str(msg.get("url", "")),
                                "ts": time.time(),
                            }
                        )
                    except Exception:
                        pass
        finally:
            sock.close()
