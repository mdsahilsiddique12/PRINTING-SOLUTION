"""
TrayBeam Cyber Cafe — Optional Full-Control Staff PC Agent
Run on any Windows Staff PC to share its screen AND allow the Owner to remotely
control mouse, keyboard, media & power from the Owner's Remote Viewing section.
Uses Staff ID + PIN created by the Owner in the Admin Dashboard.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import socket
import ssl
import time

import websockets

import remote_control


async def run_agent(server_url: str, staff_id: str, pin: str, fps: float = 5.0, width: int = 1024) -> None:
    base = server_url.strip().rstrip("/")
    ws_base = base.replace("https://", "wss://").replace("http://", "ws://")
    hostname = socket.gethostname()
    ws_url = f"{ws_base}/ws/staff-agent?staff_id={staff_id.upper()}&pin={pin}&hostname={hostname}"

    ssl_ctx = None
    if ws_url.startswith("wss://"):
        ssl_ctx = ssl._create_unverified_context()

    print(f"Connecting Staff Agent [{staff_id.upper()}] on {hostname} -> {base}")
    while True:
        try:
            async with websockets.connect(ws_url, ssl=ssl_ctx, max_size=8 * 1024 * 1024) as ws:
                print("[CONNECTED] Owner can now view & control this PC from Remote Viewing!")

                async def sender() -> None:
                    interval = 1.0 / max(1.0, fps)
                    while True:
                        t0 = time.perf_counter()
                        frame = await asyncio.to_thread(remote_control.capture_screen_jpeg, width, 58, True)
                        await ws.send(frame)
                        await asyncio.sleep(max(0.05, interval - (time.perf_counter() - t0)))

                async def receiver() -> None:
                    while True:
                        raw = await ws.recv()
                        if not isinstance(raw, str):
                            continue
                        cmd = json.loads(raw)
                        t = str(cmd.get("type", "")).lower()
                        if t == "move_rel":
                            remote_control.mouse_move_relative(cmd.get("dx", 0), cmd.get("dy", 0))
                        elif t == "move_abs" and cmd.get("nx") is not None:
                            remote_control.mouse_move_normalized(cmd["nx"], cmd["ny"])
                        elif t == "click":
                            remote_control.mouse_click(cmd.get("button", "left"), bool(cmd.get("double")), cmd.get("nx"), cmd.get("ny"))
                        elif t == "mouse_state":
                            remote_control.mouse_button_state(cmd.get("button", "left"), bool(cmd.get("down")))
                        elif t == "scroll":
                            remote_control.mouse_scroll(cmd.get("dy", 0), cmd.get("dx", 0))
                        elif t == "text":
                            remote_control.keyboard_type(cmd.get("text", ""), bool(cmd.get("press_enter")))
                        elif t == "key":
                            remote_control.keyboard_press(cmd.get("key", ""))
                        elif t == "hotkey":
                            remote_control.keyboard_hotkey(cmd.get("hotkey", ""))
                        elif t == "raw_key":
                            remote_control.keyboard_send_raw_key(cmd.get("key", ""), bool(cmd.get("ctrl")), bool(cmd.get("shift")), bool(cmd.get("alt")), bool(cmd.get("meta")))
                        elif t == "media":
                            remote_control.media_action(cmd.get("action", ""))
                        elif t == "power" and cmd.get("action") == "lock":
                            remote_control.system_power_action("lock")

                t1 = asyncio.create_task(sender())
                t2 = asyncio.create_task(receiver())
                await asyncio.wait([t1, t2], return_when=asyncio.FIRST_COMPLETED)
                t1.cancel()
                t2.cancel()
        except Exception as e:
            print(f"[RECONNECTING] {e} — retrying in 3s...")
            await asyncio.sleep(3.0)


def main() -> None:
    p = argparse.ArgumentParser(description="TrayBeam Cyber Cafe Staff PC Agent")
    p.add_argument("--server", required=True, help="Owner server URL, e.g. https://192.168.1.4:8444")
    p.add_argument("--id", required=True, help="Staff ID created by Owner, e.g. S101")
    p.add_argument("--pin", required=True, help="Staff PIN")
    p.add_argument("--fps", type=float, default=5.0)
    args = p.parse_args()
    asyncio.run(run_agent(args.server, args.id, args.pin, fps=args.fps))


if __name__ == "__main__":
    main()
