#!/usr/bin/env python3
"""ak820ctl: native control for the AJAZZ AK820 MAX (Shinetek 1a2c:a036 / 8fff dongle).

Linux talks to the keyboard through /dev/hidraw directly; Windows and macOS use the
cross-platform hidapi backend (the 'hid' package). Bluetooth control is Linux-only.

Protocol as implemented by arafatamim/OpenRGBAK820Plugin (GPL-2.0-or-later):
64-byte output reports on the 0xFF02 vendor interface, no report ID,
laid out as  AA 55 CC 33 <cmd> <payload...>  zero-padded.

Over Bluetooth (LE) the HID descriptor has no vendor interface; the same packets go to the
vendor GATT service 0xAE40, characteristic 0xAE41 (write-without-response, MTU 64 -> 61-byte
payload), via BlueZ over D-Bus. Battery comes from the standard Battery Service (0x2A19).
"""
import argparse
import glob
import os
import select
import sys
import time

VID = 0x1A2C
PIDS = {0xA036, 0x8FFF}
HEADER = bytes([0xAA, 0x55, 0xCC, 0x33])

CMD_EFFECT = 0x07
CMD_CUSTOM_ARM = 0x0B
CMD_BATTERY = 0x0E
CMD_KEYS_FIRST = 0xF6  # F6..FB, 18 RGB slots each

GAP = 0.005  # dongle drops packets sent faster; raise to 0.02 if rows are skipped

BLE_SERVICE = "0000ae40-0000-1000-8000-00805f9b34fb"
BLE_WRITE = "0000ae41-0000-1000-8000-00805f9b34fb"
BLE_BATTERY = "00002a19-0000-1000-8000-00805f9b34fb"
BLUEZ_PREFIX = "/org/bluez/"
IS_LINUX = sys.platform.startswith("linux")

# id, takes speed, takes colour
EFFECTS = {
    "static": (6, False, True),
    "breathing": (7, True, True),
    "spectrum": (4, True, False),
    "ripple-lr": (0, True, True),
    "starry": (1, True, False),
    "ripple-ud": (2, True, True),
    "ejection": (3, True, True),
    "kaleidoscope": (5, True, True),
    "cross": (8, True, True),
    "key-breathing": (10, True, True),
    "picture-scroll": (11, True, True),
    "top-bottom": (14, True, True),
    "rain": (15, True, True),
    "windmill": (16, True, True),
    "sine": (17, True, True),
    "horse": (18, True, True),
}
MODE_CUSTOM = 0x17

COLOURS = ["red", "green", "blue", "yellow", "magenta", "cyan", "white", "rainbow"]

# key name -> LED slot (vendor layout kb-k600t.xml key_index)
KEYMAP = {
    "esc": 15, "f1": 14, "f2": 13, "f3": 12, "f4": 11, "f5": 10, "f6": 9, "f7": 8,
    "f8": 7, "f9": 6, "f10": 5, "f11": 4, "f12": 3, "delete": 43,
    "grave": 16, "1": 17, "2": 18, "3": 19, "4": 20, "5": 21, "6": 22, "7": 23,
    "8": 24, "9": 25, "0": 26, "minus": 27, "equal": 28, "backspace": 29, "home": 31,
    "tab": 57, "q": 56, "w": 55, "e": 54, "r": 53, "t": 52, "y": 51, "u": 50,
    "i": 49, "o": 48, "p": 47, "lbracket": 46, "rbracket": 45, "backslash": 44, "pgup": 32,
    "caps": 58, "a": 59, "s": 60, "d": 61, "f": 62, "g": 63, "h": 64, "j": 65,
    "k": 66, "l": 67, "semicolon": 68, "quote": 69, "enter": 70, "pgdn": 41,
    "lshift": 90, "z": 89, "x": 88, "c": 87, "v": 86, "b": 85, "n": 84, "m": 83,
    "comma": 82, "period": 81, "slash": 80, "rshift": 79, "up": 78, "end": 42,
    "lctrl": 91, "lwin": 92, "lalt": 93, "space": 94, "ralt": 95, "fn": 97,
    "rctrl": 98, "left": 99, "down": 100, "right": 101,
}


# (key, label, column, width) in quarter-key units, per row
U = 4
LAYOUT = [
    [("esc", "Esc", 0, U)] + [(f"f{i}", f"F{i}", c, U) for i, c in
        zip(range(1, 13), (5, 9, 13, 17, 22, 26, 30, 34, 39, 43, 47, 51))] + [("delete", "Del", 60, U)],
    [("grave", "`", 0, U)] + [(k, k, 4 * i, U) for i, k in enumerate("1234567890", 1)]
        + [("minus", "-", 44, U), ("equal", "=", 48, U), ("backspace", "Bksp", 52, 8), ("home", "Home", 60, U)],
    [("tab", "Tab", 0, 6)] + [(k, k.upper(), 6 + 4 * i, U) for i, k in enumerate("qwertyuiop")]
        + [("lbracket", "[", 46, U), ("rbracket", "]", 50, U), ("backslash", "\\", 54, 6), ("pgup", "PgUp", 60, U)],
    [("caps", "Caps", 0, 7)] + [(k, k.upper(), 7 + 4 * i, U) for i, k in enumerate("asdfghjkl")]
        + [("semicolon", ";", 43, U), ("quote", "'", 47, U), ("enter", "Enter", 51, 9), ("pgdn", "PgDn", 60, U)],
    [("lshift", "Shift", 0, 9)] + [(k, k.upper(), 9 + 4 * i, U) for i, k in enumerate("zxcvbnm")]
        + [("comma", ",", 37, U), ("period", ".", 41, U), ("slash", "/", 45, U), ("rshift", "Shift", 49, 7),
           ("up", "↑", 56, U), ("end", "End", 60, U)],
    [("lctrl", "Ctrl", 0, 5), ("lwin", "Win", 5, 5), ("lalt", "Alt", 10, 5), ("space", "", 15, 25),
     ("ralt", "Alt", 40, U), ("fn", "Fn", 44, U), ("rctrl", "Ctrl", 48, U),
     ("left", "←", 52, U), ("down", "↓", 56, U), ("right", "→", 60, U)],
]

# key -> (x, y) centre in key units, for animated effects
POS = {k: ((col + w / 2) / U, r) for r, row in enumerate(LAYOUT) for k, _, col, w in row}


class HidApiNode:
    """Marker for a device found through the cross-platform hidapi backend (Windows/macOS)."""
    def __init__(self, path):
        self.path = path


def find_hidapi():
    """Locate the AK820 vendor interface with hidapi (used off Linux). Returns a HidApiNode."""
    try:
        import hid
    except ImportError:
        raise DeviceError("The 'hid' package (hidapi) is required on this platform: pip install hid")
    cands = [d for d in hid.enumerate() if d["vendor_id"] == VID and d["product_id"] in PIDS]
    vendor = [d for d in cands if d.get("usage_page") == 0xFF02]
    for d in (vendor or cands):
        return HidApiNode(d["path"])
    raise DeviceError("AK820 not found. Is it plugged in or its 2.4 GHz dongle connected? "
                      "(Bluetooth lighting control is Linux-only.)")


def find_node():
    if not IS_LINUX:
        return find_hidapi()
    for node in sorted(glob.glob("/dev/hidraw*")):
        sysdir = f"/sys/class/hidraw/{os.path.basename(node)}/device"
        try:
            uevent = open(f"{sysdir}/uevent").read()
            desc = open(f"{sysdir}/report_descriptor", "rb").read()
        except OSError:
            continue
        hid_id = next((l.split("=")[1] for l in uevent.splitlines() if l.startswith("HID_ID=")), None)
        if not hid_id:
            continue
        _, vid, pid = hid_id.split(":")
        if int(vid, 16) == VID and int(pid, 16) in PIDS and desc[:3] == b"\x06\x02\xff":
            return node
    node = find_ble()
    if node:
        return node
    raise DeviceError("AK820 not found. Is it plugged in, its dongle connected, or paired over Bluetooth?")


def bluez_objects():
    import dbus
    bus = dbus.SystemBus()
    return bus, dbus.Interface(bus.get_object("org.bluez", "/"),
                               "org.freedesktop.DBus.ObjectManager").GetManagedObjects()


def find_ble():
    """BlueZ object path of a connected AK820 that exposes the vendor GATT service, or None."""
    try:
        _, objs = bluez_objects()
    except Exception:  # no dbus-python, or BlueZ not running
        return None
    for path, ifaces in objs.items():
        dev = ifaces.get("org.bluez.Device1")
        if not dev or not dev.get("Connected") or not dev.get("ServicesResolved"):
            continue
        alias = str(dev.get("Modalias", "")).lower()  # e.g. usb:v1A2CpA036d0024
        if not any(alias.startswith(f"usb:v{VID:04x}p{pid:04x}") for pid in PIDS):
            continue
        if ble_char(objs, path, BLE_WRITE, BLE_SERVICE):
            return str(path)
    return None


def ble_char(objs, dev_path, uuid, service_uuid=None):
    """Path of the characteristic `uuid` under device `dev_path` (optionally inside `service_uuid`)."""
    for path, ifaces in sorted(objs.items()):
        char = ifaces.get("org.bluez.GattCharacteristic1")
        if not char or not path.startswith(dev_path + "/") or str(char["UUID"]) != uuid:
            continue
        if service_uuid is None:
            return str(path)
        service = objs.get(char["Service"], {}).get("org.bluez.GattService1", {})
        if str(service.get("UUID")) == service_uuid:
            return str(path)
    return None


def describe(node):
    """Human-readable name for a device node returned by find_node()."""
    if isinstance(node, HidApiNode):
        return "USB / 2.4 GHz dongle (hidapi)"
    if node.startswith(BLUEZ_PREFIX):
        return "Bluetooth " + node.rsplit("dev_", 1)[-1].replace("_", ":")
    return node


class DeviceError(Exception):
    pass


class Keyboard:
    def __init__(self, node=None):
        node = node or find_node()
        self.hid = None
        self.ble = isinstance(node, str) and node.startswith(BLUEZ_PREFIX)
        if self.ble:
            self.open_ble(node)
            return
        if isinstance(node, HidApiNode):
            self.open_hidapi(node.path)
            return
        try:
            self.fd = os.open(node, os.O_RDWR)
        except PermissionError:
            raise DeviceError(f"Permission denied on {node}: install 70-ajazz-ak820.rules and replug.")

    def open_hidapi(self, path):
        import hid
        self.hid = hid.device()
        self.hid.open_path(path)
        self.fd = None

    def open_ble(self, node):
        import dbus
        self.dbus = dbus
        try:
            bus, objs = bluez_objects()
            path, battery = ble_char(objs, node, BLE_WRITE, BLE_SERVICE), ble_char(objs, node, BLE_BATTERY)
            if not path:
                raise DeviceError("AK820 Bluetooth lighting service not found.")
            iface = "org.bluez.GattCharacteristic1"
            self.char = dbus.Interface(bus.get_object("org.bluez", path), iface)
            self.battery_props = battery and dbus.Interface(bus.get_object("org.bluez", battery),
                                                            "org.freedesktop.DBus.Properties")
            try:  # a socket is much faster than one D-Bus call per packet; only one holder at a time
                fd, mtu = self.char.AcquireWrite({})
                self.fd, self.ble_len = fd.take(), min(64, int(mtu) - 3)
            except dbus.exceptions.DBusException:
                self.fd, self.ble_len = None, 61  # another process holds it: use WriteValue
        except dbus.exceptions.DBusException as e:
            raise DeviceError(f"Bluetooth: {e.get_dbus_message()}")

    def ble_battery(self, timeout):
        """The keyboard answers reads of 0x2A19 with nothing, but notifies the level; BlueZ caches
        the last notified value, so subscribe and wait for it to appear."""
        if not self.battery_props:
            return None
        iface, dbus = "org.bluez.GattCharacteristic1", self.dbus
        try:
            try:
                self.battery_props.get_dbus_method("StartNotify", iface)()
            except dbus.exceptions.DBusException:
                pass  # already notifying
            end = time.time() + timeout
            while True:
                value = self.battery_props.Get(iface, "Value")
                if value or time.time() > end:
                    return int(value[0]) if value else None
                time.sleep(0.05)
        except dbus.exceptions.DBusException:
            return None

    def close(self):
        if self.hid is not None:
            self.hid.close()
        elif self.fd is not None:
            os.close(self.fd)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def send(self, cmd, payload=b""):
        pkt = HEADER + bytes([cmd]) + bytes(payload)
        if not self.ble:
            buf = b"\0" + pkt.ljust(64, b"\0")  # leading 0 = report ID 0 (no numbered report)
            if self.hid is not None:
                self.hid.write(buf)
            else:
                os.write(self.fd, buf)
            return
        pkt = pkt.ljust(self.ble_len, b"\0")[:self.ble_len]
        if self.fd is not None:
            os.write(self.fd, pkt)
            return
        try:
            self.char.WriteValue(self.dbus.ByteArray(pkt), {"type": "command"})
        except self.dbus.exceptions.DBusException as e:
            raise DeviceError(f"Bluetooth: {e.get_dbus_message()}")

    def drain(self):
        if self.hid is not None:
            self.hid.set_nonblocking(True)
            while self.hid.read(64):
                pass
            self.hid.set_nonblocking(False)
            return
        while select.select([self.fd], [], [], 0)[0]:
            os.read(self.fd, 64)

    def battery(self, timeout=2.0):
        if self.ble:
            return self.ble_battery(timeout)
        self.drain()
        self.send(CMD_BATTERY)
        end = time.time() + timeout
        while (left := end - time.time()) > 0:
            if self.hid is not None:
                r = bytes(self.hid.read(64, int(left * 1000) or 1))
            elif select.select([self.fd], [], [], left)[0]:
                r = os.read(self.fd, 64)
            else:
                continue
            if r[:5] == HEADER + bytes([CMD_BATTERY]):
                return r[5]
        return None

    def effect(self, name, brightness=4, speed=3, colour="rainbow"):
        eid, _, _ = EFFECTS[name]
        self.send(CMD_EFFECT, [eid, brightness, speed, 0, COLOURS.index(colour)])

    def custom(self, slots):
        """slots: dict slot -> (r, g, b). Unlisted keys are off."""
        self.begin_custom()
        self.frame(slots)

    def require_per_key(self):
        if self.ble:  # BLE firmware ignores these, and the arm command stops it obeying effects
            raise DeviceError("Per-key and animated lighting need the USB cable or 2.4 GHz dongle; "
                              "over Bluetooth only the built-in effects work.")

    def begin_custom(self):
        """Switch to per-key mode; afterwards frame() alone updates the LEDs."""
        self.require_per_key()
        self.send(CMD_EFFECT, [MODE_CUSTOM, 4, 3, 0, COLOURS.index("rainbow")])
        time.sleep(GAP)
        self.send(CMD_CUSTOM_ARM)

    def frame(self, slots):
        self.require_per_key()
        frame = bytearray(6 * 54)
        for slot, rgb in slots.items():
            frame[slot * 3:slot * 3 + 3] = bytes(min(c, 254) for c in rgb)
        for i in range(6):
            time.sleep(GAP)
            self.send(CMD_KEYS_FIRST + i, frame[i * 54:(i + 1) * 54])


def parse_rgb(s):
    s = s.lstrip("#")
    if len(s) != 6:
        raise argparse.ArgumentTypeError(f"bad colour {s!r}, use RRGGBB")
    return tuple(int(s[i:i + 2], 16) for i in (0, 2, 4))


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--device", help="hidraw node (default: autodetect)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("battery", help="read battery percentage")
    sub.add_parser("list", help="list effects, colours and key names")

    e = sub.add_parser("effect", help="select a built-in lighting effect")
    e.add_argument("name", choices=EFFECTS)
    e.add_argument("-b", "--brightness", type=int, default=4, choices=range(5))
    e.add_argument("-s", "--speed", type=int, default=3, choices=range(5))
    e.add_argument("-c", "--colour", default="rainbow", choices=COLOURS)

    c = sub.add_parser("custom", help="per-key colours, e.g. all=202020 w=ff0000 a=ff0000")
    c.add_argument("assign", nargs="+", metavar="KEY=RRGGBB")

    sub.add_parser("off", help="turn all LEDs off (custom mode, all black)")

    args = ap.parse_args()

    if args.cmd == "list":
        print("effects:", " ".join(EFFECTS))
        print("colours:", " ".join(COLOURS))
        print("keys:   ", " ".join(KEYMAP))
        return

    try:
        kb = Keyboard(args.device)
    except DeviceError as e:
        sys.exit(str(e))
    try:
        if args.cmd == "battery":
            pct = kb.battery()
            print(f"{pct}%" if pct is not None else "no battery reply")
        elif args.cmd == "effect":
            kb.effect(args.name, args.brightness, args.speed, args.colour)
        elif args.cmd == "off":
            kb.custom({})
        elif args.cmd == "custom":
            slots = {}
            for a in args.assign:
                key, _, val = a.partition("=")
                rgb = parse_rgb(val)
                if key.lower() == "all":
                    slots.update({s: rgb for s in KEYMAP.values()})
                elif key.lower() in KEYMAP:
                    slots[KEYMAP[key.lower()]] = rgb
                else:
                    sys.exit(f"unknown key {key!r} (see: ak820ctl list)")
            kb.custom(slots)
    except DeviceError as e:
        sys.exit(str(e))
    finally:
        kb.close()


if __name__ == "__main__":
    main()
