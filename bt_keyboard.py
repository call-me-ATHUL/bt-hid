#!/usr/bin/env python3
"""Send keystrokes from this laptop to a Windows PC as a BLE HoG keyboard.

Registers BlueZ's hog-device.bt HID GATT app (service 0x1812, keyboard
appearance), advertises, and once Windows connects+pairs, writes HID
input reports. Usage:

  python3 bt_keyboard.py --key enter      # send Enter once connected
  python3 bt_keyboard.py --key enter --hold 120   # keep advertising 120s

Report format (8 bytes, no transaction-type byte on BLE):
  byte0 modifiers, byte1 reserved, bytes2-7 HID usages (0x28 = Enter).
"""
import argparse, subprocess, sys, threading, time

HERE = "/home/athul/Projects/bt-hid"
EXIT_KEY = {"enter": 0x28, "esc": 0x29, "space": 0x2C, "tab": 0x2B,
            "backspace": 0x2A, "a": 0x04, "b": 0x05, "c": 0x06}

def report(usage):
    return " ".join(f"{b:02x}" for b in [0, 0, usage, 0, 0, 0, 0, 0])

RELEASE = "00 00 00 00 00 00 00 00"

class Ctl:
    def __init__(self):
        self.p = subprocess.Popen(
            ["bluetoothctl", "-a", "auto:NoInputNoOutput",
             "--init-script", f"{HERE}/hog-device.bt"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True, bufsize=1)
        self.lock = threading.Lock()
        self.connected = threading.Event()
        self.bonded = threading.Event()
        self.lines = []
        threading.Thread(target=self._pump, daemon=True).start()
    def _pump(self):
        for line in self.p.stdout:
            line = line.rstrip()
            with self.lock:
                self.lines.append(line)
            print(line, flush=True)
            if "Connected: yes" in line:
                self.connected.set()
            if "ServicesResolved: yes" in line or "Paired: yes" in line:
                self.bonded.set()
    def cmd(self, s):
        print(f">>> {s}", flush=True)
        with self.lock:
            self.p.stdin.write(s + "\n"); self.p.stdin.flush()
    def tail(self, n=40):
        with self.lock:
            return "\n".join(self.lines[-n:])

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--key", default="enter", choices=list(EXIT_KEY))
    ap.add_argument("--hold", type=int, default=600, help="seconds to keep advertising")
    ap.add_argument("--once", action="store_true", help="exit after sending")
    args = ap.parse_args()

    ctl = Ctl()
    time.sleep(1.5)
    ctl.cmd("advertise on")
    deadline = time.time() + 15
    while time.time() < deadline and "Advertising object registered" not in ctl.tail(60):
        time.sleep(0.5)
    if "Advertising object registered" not in ctl.tail(60):
        print("ERROR: advertising did not register; last output:", file=sys.stderr)
        print(ctl.tail(30), file=sys.stderr)
        return 1
    print("ADVERTISING: on Windows open Settings > Bluetooth & devices > "
          "Add device > Bluetooth and pick 'athul-lenovo-thinkpadt480s'.", flush=True)

    sent = False
    start = time.time()
    while time.time() - start < args.hold:
        if ctl.connected.is_set() and not sent:
            # Give Windows time to bond + subscribe notifications.
            time.sleep(2)
            ctl.bonded.wait(timeout=20)
            time.sleep(1)
            ctl.cmd("gatt.select-attribute local /org/bluez/app/service0/chrc2")
            time.sleep(0.5)
            press = report(EXIT_KEY[args.key])
            print(f"SENDING press {press} ({args.key})", flush=True)
            ctl.cmd(f'gatt.write "{press}"')
            time.sleep(0.25)
            ctl.cmd(f'gatt.write "{RELEASE}"')
            sent = True
            print("SENT (press+release). If Windows did not receive it, keep "
                  "the window focused and check pairing completed.", flush=True)
            if args.once:
                break
        time.sleep(1)
    ctl.cmd("advertise off")
    ctl.cmd("quit")
    return 0

if __name__ == "__main__":
    sys.exit(main())
