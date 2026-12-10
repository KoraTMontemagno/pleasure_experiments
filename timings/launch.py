from vibrate import go_vibrate
import asyncio
import os

subject = "pilot-1"

asyncio.run(go_vibrate(duration = 1.5, intensity = 0.5, repeats = 10, mode ="multiple", delay = 1, subject =subject))


