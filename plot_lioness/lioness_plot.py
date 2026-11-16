#!/usr/bin/env python3
"""Plot raw BLE notification bytes from a Lioness device."""

import argparse
import asyncio
from collections import defaultdict, deque
import queue
import threading
import time

import matplotlib.pyplot as plt
from matplotlib.animation import FuncAnimation
from bleak import BleakClient, BleakScanner

RX_CHARACTERISTIC = "d973f2e6-b19e-11e2-9e96-0800200c9a66"
TX_CHARACTERISTIC = "d973f2f4-b19e-11e2-9e96-0800200c9a66"
INIT_COMMAND = bytes([0x01, 0xAA, 0xAA, 0xBB, 0xCC, 0x10])
SCAN_TIMEOUT_SECONDS = 15
PLOT_WINDOW_SECONDS = 10
MAX_SAMPLES = 600
PLOTTED_BYTE_INDICES = (2, 3, 4, 5)
PLOT_FONT_SIZE = 14
PLOT_TITLE_FONT_SIZE = 18

events = queue.Queue()
stop_event = threading.Event()


async def connect_and_listen(address):
    try:
        events.put(("status", f"Scanning for {address}..."))
        devices = await BleakScanner.discover(timeout=SCAN_TIMEOUT_SECONDS)
        device = next(
            (d for d in devices if d.address.casefold() == address.casefold()),
            None,
        )
        if device is None:
            found = ", ".join(
                f"{d.name or '(unnamed)'} [{d.address}]" for d in devices
            )
            details = found or "No BLE devices found."
            raise RuntimeError(
                f"{address} was not seen during the BLE scan. "
                f"Devices found: {details} "
                "Make sure the Lioness is disconnected from Intiface and "
                "Ubuntu Bluetooth settings, then try again."
            )

        async with BleakClient(device) as client:
            events.put(("status", f"Connected to {address}"))

            def on_notification(_sender, data):
                events.put(("data", (time.monotonic(), bytes(data))))

            await client.start_notify(RX_CHARACTERISTIC, on_notification)
            await client.write_gatt_char(TX_CHARACTERISTIC, INIT_COMMAND, response=True)
            events.put(("status", "Listening for notifications"))

            while not stop_event.is_set():
                await asyncio.sleep(0.1)

            await client.stop_notify(RX_CHARACTERISTIC)
    except Exception as exc:
        events.put(("error", str(exc)))


def run_connection(address):
    asyncio.run(connect_and_listen(address))


def main():
    parser = argparse.ArgumentParser(
        description="Plot raw Lioness BLE notification bytes."
    )
    parser.add_argument(
        "address",
        nargs="?",
        default="00:3C:84:12:4E:9D",
        help="BLE address (default: 00:3C:84:12:4E:9D)",
    )
    args = parser.parse_args()

    threading.Thread(
        target=run_connection,
        args=(args.address,),
        daemon=True,
    ).start()

    samples = defaultdict(lambda: deque(maxlen=MAX_SAMPLES))
    lines = {}
    axes = []
    status = "Connecting..."
    first_notification_time = None

    fig = plt.figure(figsize=(14, 8))
    title = fig.suptitle(
        "Lioness raw notification bytes",
        fontsize=PLOT_TITLE_FONT_SIZE,
    )
    grid = fig.subplots(2, 2, sharex=True, squeeze=False)
    for index, ax in zip(PLOTTED_BYTE_INDICES, grid.flat):
        axes.append(ax)
        ax.set_title(f"Byte {index}", fontsize=PLOT_FONT_SIZE)
        ax.set_ylim(0, 255)
        ax.set_xlabel("Time (seconds)", fontsize=PLOT_FONT_SIZE)
        ax.tick_params(axis="both", labelsize=PLOT_FONT_SIZE - 2)
        ax.grid(True)
        (lines[index],) = ax.plot([], [])
    fig.tight_layout(rect=(0, 0, 1, 0.94))

    def update(_frame):
        nonlocal first_notification_time, status

        while True:
            try:
                kind, payload = events.get_nowait()
            except queue.Empty:
                break

            if kind == "status":
                status = payload
                print(payload)
            elif kind == "error":
                status = f"Error: {payload}"
                print(status)
            else:
                timestamp, data = payload
                if first_notification_time is None:
                    first_notification_time = timestamp
                elapsed = timestamp - first_notification_time
                print(f"{elapsed:8.2f}s  {data.hex(' ')}")

                for index in PLOTTED_BYTE_INDICES:
                    if index < len(data):
                        samples[index].append((elapsed, data[index]))

        for index, line in lines.items():
            points = samples[index]
            line.set_data(
                [point[0] for point in points],
                [point[1] for point in points],
            )
        populated_samples = [points for points in samples.values() if points]
        if populated_samples:
            latest = max(points[-1][0] for points in populated_samples)
            for ax in axes:
                ax.set_xlim(
                    max(0, latest - PLOT_WINDOW_SECONDS),
                    max(PLOT_WINDOW_SECONDS, latest),
                )

        title.set_text(f"Lioness raw notification bytes — {status}")
        return list(lines.values())

    animation = FuncAnimation(
        fig,
        update,
        interval=100,
        blit=False,
        cache_frame_data=False,
    )
    try:
        plt.show()
    except KeyboardInterrupt:
        print("Stopping...")
    finally:
        stop_event.set()
        plt.close(fig)


if __name__ == "__main__":
    main()
