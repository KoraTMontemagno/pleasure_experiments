import asyncio
from buttplug import ButtplugClient, DeviceOutputCommand, OutputType
import numpy as np
import time
import pandas as pd
import datetime
import os

async def vibrate_device(device, duration=2, intensity=0.5):
    if device.has_output(OutputType.VIBRATE):
        await device.run_output(DeviceOutputCommand(OutputType.VIBRATE, intensity))
        await asyncio.sleep(duration)
        await device.stop()  # stops immediately


async def go_vibrate(duration, intensity, repeats = 10, mode = "multiple", delay = 1, subject = "pilot"):
    client = ButtplugClient("My Client")
    await client.connect("ws://127.0.0.1:12345")
    rng = np.random.default_rng(seed=42)
    
    # Scan once
    await client.start_scanning()
    await asyncio.sleep(5)
    await client.stop_scanning()

    if mode == "multiple":
        intensities = rng.choice(
            [0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0],
            size=repeats
        )
    if mode == "single":
        intensities = [intensity]*repeats

    #initialize
    start_times = []
    stop_times = []
    trials = []
    intensities_list = []
    iso_times_start = []
    ISIs = []
    durations = []

    #vibrate and collect timings
    for i in range(repeats):
        for device in client.devices.values():

            iso_time = datetime.datetime.now().isoformat(timespec = "milliseconds")
            start_time = time.time()

            await vibrate_device(device, duration, intensities[i])

            stop_time = time.time()

            if i == 0:
                ISI = 0

            else:
                ISI = start_time - start_times[i-1]
            
            ISIs.append(ISI)

            print(f"\n\n--Trial ({i+1}/{repeats})")
            print(f"start: {start_time}\nstop: {stop_time}\nISI: {ISI}")
            print(f"Intensity: {intensities[i]}")
            start_times.append(start_time)
            stop_times.append(stop_time)
            intensities_list.append(intensities[i])
            durations.append(stop_time - start_time)
            trials.append(i+1)
            iso_times_start.append(iso_time)

        await asyncio.sleep(delay)  # small pause before next pulse

    await client.disconnect()

    df_trials = pd.DataFrame({
        'Trial': trials,
        'start_times': start_times,
        'stop_times': stop_times,
        'ISIs': ISIs,
        'duration': durations,
        "iso_times_start": iso_times_start,
        'intensities': intensities_list,
    })
    os.makedirs("data/", exist_ok=True)
    df_trials.to_csv(f"data/{subject}_trial_data.csv", index=False)
#asyncio.run(go_vibrate())

async def scan_for_devices():
    client = ButtplugClient("My Client")
    await client.connect("ws://127.0.0.1:12345")
    #Print("Scanning for devices")

    # Scan once
    await client.start_scanning()
    await asyncio.sleep(5)
    await client.stop_scanning()
    print("Devices found:", client.devices)

    return client



