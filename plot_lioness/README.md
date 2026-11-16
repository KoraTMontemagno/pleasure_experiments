# Plot Lioness BLE notifications

This utility connects directly to a Lioness BLE device, enables notifications,
sends the initialization command used by Buttplug, and plots each received byte.
The plot is of **raw notification bytes**, not decoded pressure values; the
Lioness 2 pressure packet format has not yet been confirmed.

Close Intiface before running the script so it releases the BLE connection.
The script scans for the supplied BLE address for 15 seconds before connecting;
the device must be advertising and not actively connected to another app.

## Ubuntu setup

Install the system packages needed for a Python virtual environment and
Matplotlib's graphical window:

```bash
sudo apt install python3-venv python3-tk
```

Create a virtual environment and install the Python dependencies:

```bash
cd plot_lioness
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

Run with the Lioness address from the question as the default:

```bash
python lioness_plot.py
```

Or pass a different BLE address:

```bash
python lioness_plot.py 00:3C:84:12:4E:9D
```

The terminal prints each notification's timestamp and hex bytes while the plot
shows byte positions 2, 3, 4, and 5 in separate, larger-font mini-plots. The
plot follows a rolling 10-second window that starts with the first notification.
Try
the sensor at rest, apply gentle pressure, and release it to compare the
packets. Do not apply hard pressure. If the address is not found, the script
prints the BLE devices it saw during the scan. Check that the Lioness is
advertising and disconnect it (but do not unpair it) from Ubuntu Bluetooth
settings before retrying. If a Lioness appears with a different address, use
that address as the command-line argument.
