#!/usr/bin/env python3
"""Read-only probe: does the keyboard answer the AK820MAX V1.0 driver's read commands?

Sends only the driver's GET commands (0x82 GetPassword, 0x84 GetLED) framed the way
OemDrv.exe frames them, adapted to this keyboard's 64-byte vendor interface, and
prints whatever comes back. No SET/write commands are sent.
"""
import glob
import os
import select
import sys
import time

VENDOR_IDS = {(0x1A2C, 0xA036), (0x258A, 0x010C), (0x3554, 0xFA09)}


def hid_info(node):
    name = os.path.basename(node)
    uevent = open(f"/sys/class/hidraw/{name}/device/uevent").read()
    hid_id = next(l for l in uevent.splitlines() if l.startswith("HID_ID="))
    _, vid, pid = hid_id.split("=")[1].split(":")
    desc = open(f"/sys/class/hidraw/{name}/device/report_descriptor", "rb").read()
    return int(vid, 16), int(pid, 16), desc


def vendor_nodes():
    for node in sorted(glob.glob("/dev/hidraw*")):
        try:
            vid, pid, desc = hid_info(node)
        except (OSError, StopIteration):
            continue
        # vendor-defined usage page 0xFFxx appears as 06 xx ff in the descriptor
        if (vid, pid) in VENDOR_IDS and desc[:1] == b"\x06" and desc[2] == 0xFF:
            yield node, vid, pid, desc


def frame(cmd, sub, length, with_rid):
    """Driver header: [rid=6][cmd][sub][0][npkt=1][idx=0][len lo][len hi] + zero data."""
    hdr = bytes([cmd, sub, 0, 1, 0, length & 0xFF, length >> 8])
    body = (bytes([0x06]) + hdr) if with_rid else hdr
    return body.ljust(64, b"\0")


def drain(fd):
    while select.select([fd], [], [], 0.05)[0]:
        os.read(fd, 64)


def transact(fd, pkt, timeout=0.5):
    drain(fd)
    os.write(fd, b"\0" + pkt)  # leading 0 = "no report ID" for hidraw
    replies = []
    end = time.time() + timeout
    while time.time() < end:
        if select.select([fd], [], [], max(0, end - time.time()))[0]:
            replies.append(os.read(fd, 64))
    return replies


def main():
    nodes = list(vendor_nodes())
    if not nodes:
        sys.exit("No AJAZZ vendor interface found (is the keyboard/dongle plugged in?).")
    for node, vid, pid, desc in nodes:
        print(f"== {node}  {vid:04x}:{pid:04x}  descriptor={desc.hex()}")
        try:
            fd = os.open(node, os.O_RDWR)
        except PermissionError:
            sys.exit(f"Permission denied on {node}: install the udev rule first (see README).")
        try:
            tests = [
                ("GetPassword 0x82", 0x82, 0x01, 6),
                ("GetLED 0x84", 0x84, 0x00, 0x80),
            ]
            for label, cmd, sub, length in tests:
                for with_rid in (True, False):
                    pkt = frame(cmd, sub, length, with_rid)
                    try:
                        replies = transact(fd, pkt)
                    except OSError as e:
                        print(f"  {label:18} rid={int(with_rid)}  write error: {e}")
                        continue
                    print(f"  {label:18} rid={int(with_rid)}  sent {pkt[:10].hex()}…")
                    if not replies:
                        print("      (no reply)")
                    for r in replies:
                        print(f"      reply: {r.hex()}")
        finally:
            os.close(fd)


if __name__ == "__main__":
    main()
