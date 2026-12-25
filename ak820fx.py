#!/usr/bin/env python3
"""ak820fx: animated per-key effects streamed from the PC (they run only while this runs).

Key presses are read from the AK820's own /dev/input/event* nodes, so typing on
other keyboards doesn't trigger anything.
"""
import argparse
import colorsys
import glob
import math
import os
import random
import select
import struct
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import ak820ctl as kbd  # noqa: E402

EV_KEY = 1
EVENT = struct.Struct("llHHi")  # struct input_event on 64-bit Linux

# evdev key code -> ak820ctl key name
EVDEV_KEYS = {
    1: "esc", 2: "1", 3: "2", 4: "3", 5: "4", 6: "5", 7: "6", 8: "7", 9: "8", 10: "9", 11: "0",
    12: "minus", 13: "equal", 14: "backspace", 15: "tab", 16: "q", 17: "w", 18: "e", 19: "r",
    20: "t", 21: "y", 22: "u", 23: "i", 24: "o", 25: "p", 26: "lbracket", 27: "rbracket",
    28: "enter", 29: "lctrl", 30: "a", 31: "s", 32: "d", 33: "f", 34: "g", 35: "h", 36: "j",
    37: "k", 38: "l", 39: "semicolon", 40: "quote", 41: "grave", 42: "lshift", 43: "backslash",
    44: "z", 45: "x", 46: "c", 47: "v", 48: "b", 49: "n", 50: "m", 51: "comma", 52: "period",
    53: "slash", 54: "rshift", 56: "lalt", 57: "space", 58: "caps",
    59: "f1", 60: "f2", 61: "f3", 62: "f4", 63: "f5", 64: "f6", 65: "f7", 66: "f8", 67: "f9",
    68: "f10", 87: "f11", 88: "f12", 97: "rctrl", 100: "ralt", 102: "home", 103: "up",
    104: "pgup", 105: "left", 106: "right", 107: "end", 108: "down", 109: "pgdn",
    111: "delete", 125: "lwin",
}


def event_nodes():
    """The AK820's input event nodes (wired, dongle or Bluetooth)."""
    for ev in sorted(glob.glob("/sys/class/input/event*")):
        try:
            vid = int(open(f"{ev}/device/id/vendor").read(), 16)
        except (OSError, ValueError):
            continue
        if vid == kbd.VID:
            yield "/dev/input/" + os.path.basename(ev)


class KeyListener(threading.Thread):
    """Calls on_press(key_name) for each AK820 key press, and on_release(key_name) when it's
    let go. Rescans when the device changes."""

    def __init__(self, on_press, on_error=None, on_release=None):
        super().__init__(daemon=True)
        self.on_press, self.on_release = on_press, on_release
        self.on_error = on_error
        self.stopped = threading.Event()

    def stop(self):
        self.stopped.set()

    def run(self):
        reported = False
        while not self.stopped.is_set():
            fds, denied = [], False
            for node in event_nodes():
                try:
                    fds.append(os.open(node, os.O_RDONLY | os.O_NONBLOCK))
                except PermissionError:
                    denied = True
                except OSError:
                    pass
            if not fds:
                if not reported and self.on_error:
                    self.on_error("Can't read AK820 key presses: install the updated udev rule "
                                  "(sudo ./install.sh) and replug the keyboard."
                                  if denied else "AK820 not found.")
                    reported = True
                self.stopped.wait(2)
                continue
            reported = False
            try:
                while not self.stopped.is_set():
                    for fd in select.select(fds, [], [], 0.5)[0]:
                        data = os.read(fd, EVENT.size * 64)
                        for off in range(0, len(data) - EVENT.size + 1, EVENT.size):
                            _, _, typ, code, value = EVENT.unpack_from(data, off)
                            if typ != EV_KEY or code not in EVDEV_KEYS:
                                continue
                            if value == 1:
                                self.on_press(EVDEV_KEYS[code])
                            elif value == 0 and self.on_release:
                                self.on_release(EVDEV_KEYS[code])
            except OSError:
                pass  # device went away; rescan
            finally:
                for fd in fds:
                    os.close(fd)


def smooth(x):
    x = min(max(x, 0.0), 1.0)
    return x * x * (3 - 2 * x)


class WaterRipple:
    """A drop hitting water: the pressed key flashes, then a train of concentric
    rings spreads outward. Later rings are fainter, and the whole train weakens
    as it spreads until it dies out at `reach` keys away."""

    name = "water-ripple"
    title = "Water Ripple"
    subtitle = "Each key press sends rings spreading out like a drop in water"
    reactive = True
    default_colour = (60, 160, 255)
    # attribute, label, min, max, default, step
    params = [("speed", "Ring speed", 3, 30, 10.0, 1), ("spacing", "Ring spacing", 1, 4, 2.0, 0.1),
              ("rings", "Rings", 1, 5, 3, 1), ("reach", "Reach", 3, 18, 9.0, 0.5)]

    def __init__(self, colour=(60, 160, 255), speed=10.0, spacing=2.0, rings=3, reach=9.0):
        rings = int(rings)
        self.colour = colour
        self.speed = speed      # keys per second
        self.spacing = spacing  # distance between rings, keys
        self.rings = rings      # rings following each press
        self.reach = reach      # radius at which the rings have died out, keys
        self.presses = []
        self.lock = threading.Lock()

    def press(self, key, now):
        if key in kbd.POS:
            with self.lock:
                self.presses.append((kbd.POS[key], now))

    def active(self):
        return bool(self.presses)

    def level(self, d, age):
        r = age * self.speed               # radius of the leading ring
        n = (r - d) / self.spacing         # how many rings behind the front this key is
        if n < -0.5 or n > self.rings - 0.5:
            return 0.0
        crest = (0.5 + 0.5 * math.cos(2 * math.pi * n)) ** 2   # bright rings, dark gaps
        train = 1 - max(n, 0) / self.rings                      # trailing rings are fainter
        spread = (1 - smooth(2 * r / self.reach - 1)) / (1 + 0.04 * d)  # fades over the last half
        return crest * train * spread

    def frame(self, now):
        with self.lock:
            limit = (self.reach + self.rings * self.spacing) / self.speed
            self.presses = [p for p in self.presses if now - p[1] < limit]
            presses = list(self.presses)
        out = {}
        for key, pos in kbd.POS.items():
            level = 0.0
            for origin, t0 in presses:
                level += self.level(math.dist(pos, origin), now - t0)  # overlapping rings add up
            level = min(level, 1.0)
            if level > 0.01:
                out[kbd.KEYMAP[key]] = tuple(round(c * level) for c in self.colour)
        return out


def seg_dist(p, a, b):
    """Distance from point p to the segment a-b."""
    ax, ay = a
    dx, dy = b[0] - ax, b[1] - ay
    L2 = dx * dx + dy * dy
    t = 0.0 if L2 == 0 else min(max(((p[0] - ax) * dx + (p[1] - ay) * dy) / L2, 0.0), 1.0)
    return math.dist(p, (ax + t * dx, ay + t * dy))


class SpiderWeb:
    """A web strand shoots up from the bottom of the board, bursts into spokes where it
    lands, weaves its rings back and forth, then pulls back in. Each shot comes from
    the opposite side to the last, so the web swings back and forth across the board.
    The web is white towards its edges; each key press blooms a new colour in its middle."""

    name = "spider-web"
    title = "Spider Web"
    subtitle = "A white web shoots across the board; key presses bloom colours in its middle"
    reactive = True
    default_colour = (235, 235, 255)
    colour_label = "Edge colour"
    params = [("speed", "Speed", 0.3, 2.5, 1.0, 0.1), ("size", "Web size", 3, 10, 6.0, 0.5),
              ("spokes", "Spokes", 4, 10, 8, 1), ("bloom", "Colour time", 0.3, 4, 1.5, 0.1)]

    # phase lengths in seconds at speed 1: shoot, burst, weave, hold, retract, rest
    PHASES = (0.35, 0.35, 0.9, 0.8, 0.5, 0.15)
    LINE = 0.65  # strand thickness, keys

    def __init__(self, colour=default_colour, speed=1.0, size=6.0, spokes=8, bloom=1.5):
        spokes = int(spokes)
        self.colour, self.speed, self.size, self.spokes = colour, speed, size, spokes
        self.bloom = bloom  # seconds a key-press colour takes to fade back to the edge colour
        self.clock, self.last = 0.0, None
        self.hue, self.pressed_at = random.random(), None

    def press(self, key, now):
        self.hue = (self.hue + 0.38) % 1.0  # a clearly different colour each press
        self.pressed_at = now

    def active(self):
        return True

    def centre_colour(self, now):
        """Colour at the middle of the web: the latest press colour, fading back to the edge colour."""
        if self.pressed_at is None:
            return self.colour
        k = math.exp(-(now - self.pressed_at) / self.bloom)
        vivid = [c * 255 for c in colorsys.hsv_to_rgb(self.hue, 1.0, 1.0)]
        return tuple(e + (v - e) * k for e, v in zip(self.colour, vivid))

    def line(self, d):
        return smooth(1 - d / self.LINE)

    def shot(self, n):
        """Origin on the bottom row and landing point on the top rows, alternating sides."""
        rng = random.Random(n)
        left = n % 2 == 0
        ox = rng.uniform(1.5, 5) if left else rng.uniform(11, 14.5)
        tx = rng.uniform(9.5, 13.5) if left else rng.uniform(2.5, 6.5)
        return (ox, 5.4), (tx, rng.uniform(0.6, 1.8)), rng.uniform(0, 2 * math.pi)

    def web_state(self, t, origin, target):
        """Where a shot is at time t (scaled seconds since it was fired)."""
        ends = [sum(self.PHASES[:i + 1]) for i in range(len(self.PHASES))]
        prog = lambda i: min(max((t - (ends[i - 1] if i else 0)) / self.PHASES[i], 0.0), 1.0)
        if t < ends[0]:                       # strand shoots out from the origin
            head, scale, weave = lerp(origin, target, ease_out(prog(0))), 0.0, 0.0
        elif t < ends[3]:                     # burst, weave and hold at the target
            head, scale, weave = target, ease_out(prog(1)), prog(2)
        else:                                 # web shrinks, strand pulls back
            r = smooth(prog(4))
            head, scale, weave = lerp(target, origin, r), 1 - r, 1.0
        return head, self.size * scale, weave, ends[2] <= t < ends[3], t < ends[4]

    def web_level(self, pos, origin, target, spin, state, now):
        head, R, weave, shimmer, strand = state
        level = 0.0
        if strand:
            level = 0.75 * self.line(seg_dist(pos, origin, head))       # the strand
            level = max(level, smooth(1 - math.dist(pos, head) / 1.1))  # bright tip
        if R > 0.05:
            dx, dy = pos[0] - target[0], pos[1] - target[1]
            d = math.hypot(dx, dy)
            ang = (math.atan2(dy, dx) - spin) % (2 * math.pi)
            # spokes radiating from the landing point
            step = 2 * math.pi / self.spokes
            off = min(ang % step, step - ang % step)
            if d <= R + 0.3:
                level = max(level, 0.9 * self.line(d * math.sin(min(off, math.pi / 2))))
            # rings woven one by one, alternating direction (the back-and-forth)
            rings = 3
            for i in range(rings):
                ri = R * (i + 1) / (rings + 0.5)
                done = min(max(weave * rings - i, 0.0), 1.0)
                if done <= 0:
                    break
                a = ang if i % 2 == 0 else 2 * math.pi - ang
                if a <= done * 2 * math.pi:
                    level = max(level, 0.8 * self.line(abs(d - ri)))
        if shimmer and level > 0:
            level *= 0.8 + 0.2 * math.sin(now * 9 + pos[0] * 1.3 - pos[1] * 0.7)
        return level

    def frame(self, now):
        # integrate time so changing speed mid-cycle doesn't jump
        if self.last is not None:
            self.clock += (now - self.last) * self.speed
        self.last = now
        n, t = divmod(self.clock, sum(self.PHASES))
        origin, target, spin = self.shot(int(n))
        state = self.web_state(t, origin, target)
        centre = self.centre_colour(now)
        out = {}
        for key, pos in kbd.POS.items():
            level = self.web_level(pos, origin, target, spin, state, now)
            if level > 0.01:
                # middle of the web takes the press colour, blending to the edge colour outward
                mix = smooth(math.dist(pos, target) / max(self.size, 1.0) * 1.3)
                rgb = (centre[i] + (self.colour[i] - centre[i]) * mix for i in range(3))
                out[kbd.KEYMAP[key]] = tuple(round(c * min(level, 1.0)) for c in rgb)
        return out


PRESET_RGB = {"red": (255, 0, 0), "green": (0, 255, 0), "blue": (0, 0, 255),
              "yellow": (255, 255, 0), "magenta": (255, 0, 255), "cyan": (0, 255, 255),
              "white": (255, 255, 255)}


class WebShooter(SpiderWeb):
    """Each key press shoots a web strand from that key across the keyboard, where it
    bursts into a web, spins and pulls back. Uses only the keyboard's preset colours;
    "rainbow" steps through them, one colour per shot."""

    name = "web-shooter"
    title = "Web Shooter"
    subtitle = "Each key press shoots a web across the board from that key"
    reactive = True
    colour_choices = list(PRESET_RGB) + ["rainbow"]
    default_colour = "rainbow"
    colour_label = "Colour"
    PHASES = (0.3, 0.3, 0.7, 0.5, 0.45)
    MAX_SHOTS = 6
    params = [("speed", "Speed", 0.3, 2.5, 1.0, 0.1), ("size", "Web size", 3, 10, 5.0, 0.5),
              ("spokes", "Spokes", 4, 10, 8, 1)]

    def __init__(self, colour="rainbow", speed=1.0, size=5.0, spokes=8):
        super().__init__(PRESET_RGB.get(colour, (255, 255, 255)), speed, size, spokes)
        self.colour = colour
        self.shots = []  # [origin, target, spin, rgb, age in scaled seconds]
        self.next_colour = 0
        self.lock = threading.Lock()

    def press(self, key, now):
        if key not in kbd.POS:
            return
        ox, oy = kbd.POS[key]
        rng = random.Random()
        # land across the board: mirror through the centre, but always travel a fair way
        tx = 15 - ox if abs(ox - 7.5) > 3 else (ox + 8 if ox < 7.5 else ox - 8)
        tx = min(max(tx + rng.uniform(-1.5, 1.5), 1.0), 14.5)
        ty = min(max(5 - oy + rng.uniform(-0.8, 0.8), 0.3), 4.7)
        if self.colour in PRESET_RGB:
            rgb = PRESET_RGB[self.colour]
        else:
            rgb = list(PRESET_RGB.values())[self.next_colour % len(PRESET_RGB)]
            self.next_colour += 1
        with self.lock:
            self.shots.append([(ox, oy), (tx, ty), rng.uniform(0, 2 * math.pi), rgb, 0.0])
            del self.shots[:-self.MAX_SHOTS]

    def active(self):
        return bool(self.shots)

    def frame(self, now):
        dt = 0.0 if self.last is None else (now - self.last) * self.speed
        self.last = now
        with self.lock:
            for shot in self.shots:
                shot[4] += dt
            self.shots = [s for s in self.shots if s[4] < sum(self.PHASES)]
            shots = [list(s) for s in self.shots]
        if not shots:
            self.last = None  # idle; don't count the wait as elapsed time
        states = [self.web_state(s[4], s[0], s[1]) for s in shots]
        out = {}
        for key, pos in kbd.POS.items():
            rgb, best = (0.0, 0.0, 0.0), 0.0
            for (origin, target, spin, colour, _), st in zip(shots, states):
                level = self.web_level(pos, origin, target, spin, st, now)
                if level > 0.01:
                    rgb = tuple(max(a, c * min(level, 1.0)) for a, c in zip(rgb, colour))
                    best = max(best, level)
            if best > 0.01:
                out[kbd.KEYMAP[key]] = tuple(round(c) for c in rgb)
        return out


def lerp(a, b, t):
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)


def ease_out(t):
    return 1 - (1 - t) ** 3


def ease_in(t):
    return t ** 3


def mix(a, b, t):
    return tuple(x + (y - x) * t for x, y in zip(a, b))


def dim(rgb, level):
    level = min(max(level, 0.0), 1.0)
    return tuple(min(255, round(c * level)) for c in rgb)


WHITE = (255, 255, 255)

# keys of each row with their x centres, for effects that travel up and down the board
ROWS = [[(k, kbd.POS[k][0]) for k, _, _, _ in row] for row in kbd.LAYOUT]


def nearest_in_row(r, x):
    return min(ROWS[r], key=lambda kx: abs(kx[1] - x))[0]


class Fire:
    """Flames lick up from the bottom row, flickering column by column. Typing stokes
    the fire so the flames climb higher, then it settles back down."""

    name = "fire"
    title = "Fire"
    subtitle = "Flames lick up from the bottom row; typing stokes them higher"
    reactive = True
    default_colour = (255, 60, 0)
    colour_label = "Flame colour"
    params = [("height", "Flame height", 1, 6, 3.0, 0.5), ("flicker", "Flicker speed", 0.3, 3, 1.0, 0.1)]

    CORE = (255, 210, 90)  # the hottest part of the flame

    def __init__(self, colour=default_colour, height=3.0, flicker=1.0):
        self.colour, self.height, self.flicker = colour, height, flicker
        self.stoke, self.clock, self.last = 0.0, 0.0, None
        self.lock = threading.Lock()

    def press(self, key, now):
        with self.lock:
            self.stoke = min(self.stoke + 0.3, 2.0)

    def active(self):
        return True

    def frame(self, now):
        dt = 0.0 if self.last is None else now - self.last
        self.last = now
        self.clock += dt * self.flicker
        with self.lock:
            self.stoke *= math.exp(-dt / 0.9)
            stoke = self.stoke
        t = self.clock
        out = {}
        for key, (x, y) in kbd.POS.items():
            tongue = self.height * (1 + 0.5 * stoke) * (0.9 + 0.4 * (
                0.5 * math.sin(x * 0.9 + t * 3.1) + 0.3 * math.sin(x * 2.3 - t * 5.7)
                + 0.2 * math.sin(x * 0.37 + t * 1.3)))
            heat = 1 - (5 - y) / max(tongue, 0.1)               # bottom row is hottest
            heat += 0.12 * math.sin(t * 13 + x * 7.1 + y * 3.3)  # crackle
            if heat > 0.02:
                rgb = mix(self.colour, self.CORE, smooth((heat - 0.6) * 2.5))
                out[kbd.KEYMAP[key]] = dim(rgb, smooth(heat * 2))
        return out


class DigitalRain:
    """Streams of light fall down the board with a bright head and a fading tail.
    Each key press drops a fresh stream from that key."""

    name = "digital-rain"
    title = "Digital Rain"
    subtitle = "Falling streams of code; each key press drops a stream from that key"
    reactive = True
    default_colour = (0, 255, 60)
    params = [("speed", "Fall speed", 2, 15, 6.0, 0.5), ("density", "Density", 0, 3, 1.0, 0.1),
              ("trail", "Trail length", 1, 5, 2.5, 0.5)]

    def __init__(self, colour=default_colour, speed=6.0, density=1.0, trail=2.5):
        self.colour, self.speed, self.density, self.trail = colour, speed, density, trail
        self.drops = []  # [x, y of the head, speed multiplier]
        self.last = None
        self.lock = threading.Lock()

    def press(self, key, now):
        if key in kbd.POS:
            x, y = kbd.POS[key]
            with self.lock:
                self.drops.append([x, y - 0.4, random.uniform(1.0, 1.3)])

    def active(self):
        return self.density > 0 or bool(self.drops)

    def frame(self, now):
        dt = 0.0 if self.last is None else min(now - self.last, 0.2)
        self.last = now
        with self.lock:
            if random.random() < self.density * 5 * dt:  # about 5 streams a second at density 1
                self.drops.append([random.uniform(0.5, 15.5), -0.6, random.uniform(0.6, 1.3)])
            for d in self.drops:
                d[1] += self.speed * d[2] * dt
            self.drops = [d for d in self.drops if d[1] - self.trail < 6]
            drops = [tuple(d) for d in self.drops]
        levels = {}
        for x, head, _ in drops:
            for r in range(len(ROWS)):
                behind = head - r  # rows between this key and the head
                if -0.5 < behind <= self.trail:
                    lvl = smooth(1 + 2 * behind) if behind < 0 else (1 - behind / self.trail) ** 1.5
                    key = nearest_in_row(r, x)
                    whiteness = smooth(1 - abs(behind) * 1.6)  # the head is nearly white
                    if lvl > levels.get(key, (0, 0))[0]:
                        levels[key] = (lvl, whiteness)
        return {kbd.KEYMAP[k]: dim(mix(self.colour, WHITE, 0.7 * w), lvl)
                for k, (lvl, w) in levels.items() if lvl > 0.01}


class Aurora:
    """Slow curtains of light drift and sway across the board, their hue wandering
    a little either side of the chosen colour."""

    name = "aurora"
    title = "Aurora"
    subtitle = "Slow curtains of light drift across the board around your chosen colour"
    reactive = False
    default_colour = (30, 255, 150)
    params = [("speed", "Drift speed", 0.1, 2, 0.5, 0.1), ("spread", "Hue spread", 0, 0.5, 0.15, 0.05),
              ("bands", "Curtains", 1, 4, 2, 1)]

    def __init__(self, colour=default_colour, speed=0.5, spread=0.15, bands=2):
        self.colour, self.speed, self.spread, self.bands = colour, speed, spread, int(bands)
        self.clock, self.last = 0.0, None

    def press(self, key, now):
        pass

    def active(self):
        return True

    def frame(self, now):
        if self.last is not None:
            self.clock += (now - self.last) * self.speed
        self.last = now
        t = self.clock
        h0, s0, v0 = colorsys.rgb_to_hsv(*(c / 255 for c in self.colour))
        out = {}
        for key, (x, y) in kbd.POS.items():
            sway = 1.7 * math.sin(t * 0.6 + y * 0.45)
            band = 0.5 + 0.5 * math.sin(x * 0.4 * self.bands + sway + t)
            shimmer = 0.5 + 0.5 * math.sin(t * 1.3 + x * 0.8 - y * 1.1)
            level = 0.08 + 0.92 * band ** 2 * (0.4 + 0.6 * shimmer)
            hue = h0 + self.spread * math.sin(x * 0.25 + y * 0.3 + t * 0.7)
            rgb = [c * 255 for c in colorsys.hsv_to_rgb(hue % 1.0, s0, v0)]
            out[kbd.KEYMAP[key]] = dim(rgb, level)
        return out


class Afterglow:
    """Each key you press lights up and slowly cools. Keys you hit over and over
    build up heat and glow towards white, so the board shows where you type most.
    A little of the glow spills onto neighbouring keys."""

    name = "afterglow"
    title = "Afterglow"
    subtitle = "Keys glow where you type and slowly cool; hammered keys heat up towards white"
    reactive = True
    default_colour = (255, 30, 120)
    params = [("fade", "Fade time", 0.3, 6, 1.5, 0.1), ("heat", "Heat per press", 0.1, 1, 0.5, 0.05),
              ("spill", "Spill to neighbours", 0, 1, 0.3, 0.05)]

    def __init__(self, colour=default_colour, fade=1.5, heat=0.5, spill=0.3):
        self.colour, self.fade, self.heat, self.spill = colour, fade, heat, spill
        self.levels = {}  # key -> heat, 0..2 (above 1 glows white)
        self.last = None
        self.lock = threading.Lock()

    def press(self, key, now):
        if key not in kbd.POS:
            return
        with self.lock:
            for k, pos in kbd.POS.items():
                d = math.dist(pos, kbd.POS[key])
                add = 0.4 + self.heat if k == key else self.spill * self.heat * smooth(1.6 - d)
                if add > 0.01:
                    self.levels[k] = min(self.levels.get(k, 0.0) + add, 2.0)

    def active(self):
        return bool(self.levels)

    def frame(self, now):
        dt = 0.0 if self.last is None else now - self.last
        self.last = now
        decay = math.exp(-dt / self.fade)
        with self.lock:
            self.levels = {k: v * decay for k, v in self.levels.items() if v * decay > 0.01}
            levels = dict(self.levels)
        if not levels:
            self.last = None
        return {kbd.KEYMAP[k]: dim(mix(self.colour, WHITE, smooth(v - 1)), v) for k, v in levels.items()}


class LaserGrid:
    """Each key press fires beams out along that key's row and column, with a
    bright flash on the key itself."""

    name = "laser-grid"
    title = "Laser Grid"
    subtitle = "Each key press fires beams along its row and column"
    reactive = True
    default_colour = (255, 0, 60)
    params = [("speed", "Beam speed", 4, 30, 11.0, 1), ("length", "Beam length", 1, 6, 3.0, 0.5)]

    def __init__(self, colour=default_colour, speed=11.0, length=3.0):
        self.colour, self.speed, self.length = colour, speed, length
        self.shots = []  # (x, row, time fired)
        self.lock = threading.Lock()

    def press(self, key, now):
        if key in kbd.POS:
            x, y = kbd.POS[key]
            with self.lock:
                self.shots.append((x, y, now))
                del self.shots[:-10]

    def active(self):
        return bool(self.shots)

    def beam(self, d, front):
        lag = front - d  # how far behind the beam's tip this key is
        return 0.0 if lag < 0 or lag > self.length else 1 - lag / self.length

    def frame(self, now):
        with self.lock:
            limit = (16 + self.length) / self.speed
            self.shots = [s for s in self.shots if now - s[2] < limit]
            shots = list(self.shots)
        levels = {}
        for x, row, t0 in shots:
            age = now - t0
            front = age * self.speed
            for k, kx in ROWS[row]:                       # along the row
                lvl = self.beam(abs(kx - x), front)
                if abs(kx - x) < 0.6:
                    lvl = max(lvl, math.exp(-age * 4))    # flash on the pressed key
                levels[k] = max(levels.get(k, 0.0), lvl)
            for r in range(len(ROWS)):                    # up and down the column
                if r != row:
                    k = nearest_in_row(r, x)
                    levels[k] = max(levels.get(k, 0.0), self.beam(abs(r - row) * 1.5, front))
        return {kbd.KEYMAP[k]: dim(mix(self.colour, WHITE, 0.6 * smooth(v * 2 - 1)), v)
                for k, v in levels.items() if v > 0.01}


class TypingTempo:
    """The whole board's colour follows how fast you're typing: the idle colour when
    you're slow or stopped, sliding round the colour wheel to the hot colour as you
    reach the target speed. Each key you press also flashes briefly."""

    name = "typing-tempo"
    title = "Typing Tempo"
    subtitle = "The whole board shifts from cool to hot as you type faster"
    reactive = True
    default_colour = (0, 110, 255)
    colour_label = "Idle colour"
    params = [("target", "Hot at (WPM)", 30, 150, 80, 5), ("glow", "Idle brightness", 0, 1, 0.3, 0.05)]

    HOT = (255, 20, 0)
    WINDOW = 4.0  # seconds of typing averaged

    def __init__(self, colour=default_colour, target=80, glow=0.3):
        self.colour, self.target, self.glow = colour, int(target), glow
        self.times, self.flashes = [], {}
        self.rate = 0.0  # smoothed 0..1 of target speed
        self.last = None
        self.lock = threading.Lock()

    def press(self, key, now):
        with self.lock:
            self.times.append(now)
            if key in kbd.KEYMAP:
                self.flashes[key] = now

    def active(self):
        return True

    def frame(self, now):
        dt = 0.0 if self.last is None else now - self.last
        self.last = now
        with self.lock:
            self.times = [t for t in self.times if now - t < self.WINDOW]
            self.flashes = {k: t for k, t in self.flashes.items() if now - t < 0.4}
            wpm = len(self.times) / self.WINDOW * 12  # 5 keystrokes per word
            flashes = dict(self.flashes)
        goal = min(wpm / max(self.target, 1), 1.0)
        self.rate += (goal - self.rate) * (1 - math.exp(-dt / 0.6))  # ease, no jumps
        # slide round the colour wheel from the idle hue to the hot hue, the short way
        h0, s0, v0 = colorsys.rgb_to_hsv(*(c / 255 for c in self.colour))
        h1, s1, v1 = colorsys.rgb_to_hsv(*(c / 255 for c in self.HOT))
        dh = (h1 - h0 + 0.5) % 1.0 - 0.5
        rgb = [c * 255 for c in colorsys.hsv_to_rgb((h0 + dh * self.rate) % 1.0,
                                                    s0 + (s1 - s0) * self.rate, v0 + (v1 - v0) * self.rate)]
        base = dim(rgb, self.glow + (1 - self.glow) * self.rate)
        out = {slot: base for slot in kbd.KEYMAP.values()}
        for k, t in flashes.items():
            out[kbd.KEYMAP[k]] = dim(mix(base, WHITE, 1 - (now - t) / 0.4), 1)
        return {s: c for s, c in out.items() if any(c)}


def hue_rgb(h):
    return tuple(c * 255 for c in colorsys.hsv_to_rgb(h % 1.0, 1.0, 1.0))


class MixedKeys:
    """Each press lights its key in the next colour round the wheel. The key stays lit
    until another key is pressed, then fades out. Each press also sends a pattern out
    from the key: a ripple, then a cross, taking turns. Holding keys
    spins each one through every colour at once, and keeps sending out patterns until
    you let go. A held key keeps the colour it was showing when released."""

    name = "mixed-keys"
    title = "Mixed Keys"
    subtitle = "Each press lights its key in the next colour and sends out a pattern; hold keys to spin every colour"
    reactive = True
    default_colour = (0, 0, 0)
    colour_label = "Background"
    params = [("step", "Colour step", 0.05, 0.5, 0.13, 0.01), ("speed", "Pattern speed", 4, 25, 12.0, 1),
              ("reach", "Pattern reach", 2, 16, 7.0, 0.5), ("spin", "Hold spin speed", 0.3, 4, 1.5, 0.1)]

    PATTERNS = ("ripple", "cross")
    HOLD = 0.25    # seconds before a press counts as a hold
    PULSE = 0.4    # seconds between patterns sent from a held key
    FADE = 0.35    # seconds for the previous key to fade out
    WIDTH = 0.9    # wavefront thickness, keys

    def __init__(self, colour=default_colour, step=0.13, speed=12.0, reach=7.0, spin=1.5):
        self.colour, self.step, self.speed, self.reach, self.spin = colour, step, speed, reach, spin
        self.hue = random.random()
        self.pattern = 0
        self.sticky = None   # (key, hue) of the key that stays lit
        self.fading = []     # (key, hue, time it started fading)
        self.waves = []      # (origin, hue, pattern, time sent)
        self.held = {}       # key -> [time pressed, hue at press, pattern, time of last pulse]
        self.lock = threading.Lock()

    def held_hue(self, h, now):
        return h[1] + max(now - h[0] - self.HOLD, 0.0) * self.spin

    def press(self, key, now):
        if key not in kbd.POS:
            return
        with self.lock:
            self.hue = (self.hue + self.step) % 1.0
            pattern = self.PATTERNS[self.pattern % len(self.PATTERNS)]
            self.pattern += 1
            if self.sticky and self.sticky[0] != key and self.sticky[0] not in self.held:
                self.fading.append((*self.sticky, now))
            self.sticky = (key, self.hue)
            self.waves.append((kbd.POS[key], self.hue, pattern, now))
            self.held[key] = [now, self.hue, pattern, now]

    def release(self, key, now):
        with self.lock:
            h = self.held.pop(key, None)
            if not h:
                return
            hue = self.held_hue(h, now)
            if self.sticky and self.sticky[0] == key:
                self.sticky = (key, hue)  # freeze on whatever colour it was showing
            else:
                self.fading.append((key, hue, now))  # another key took over while this was held

    def active(self):
        return bool(self.waves or self.fading or self.held)

    def distance(self, pattern, pos, origin):
        dx, dy = pos[0] - origin[0], pos[1] - origin[1]
        if pattern == "ripple":
            return math.hypot(dx, dy)
        # cross: only keys on the same row, or the nearest key in each other row
        if abs(dy) < 0.5:
            return abs(dx)
        key = nearest_in_row(round(pos[1]), origin[0])
        return abs(dy) * 1.5 if kbd.POS[key] == pos else math.inf

    def frame(self, now):
        with self.lock:
            for key, h in self.held.items():
                if now - h[0] > self.HOLD and now - h[3] >= self.PULSE:
                    self.waves.append((kbd.POS[key], self.held_hue(h, now), h[2], now))
                    h[3] = now
            life = (self.reach + self.WIDTH) / self.speed
            self.waves = [w for w in self.waves if now - w[3] < life][-24:]
            self.fading = [f for f in self.fading if now - f[2] < self.FADE]
            waves, fading, sticky = list(self.waves), list(self.fading), self.sticky
            held = {k: self.held_hue(h, now) for k, h in self.held.items()}

        layers = {k: [self.colour] for k in kbd.POS}
        for origin, hue, pattern, t0 in waves:
            r = (now - t0) * self.speed
            fade = 1 - smooth(r / self.reach)
            rgb = hue_rgb(hue)
            for k, pos in kbd.POS.items():
                d = self.distance(pattern, pos, origin)
                lvl = smooth(1 - abs(d - r) / self.WIDTH) * fade
                if lvl > 0.01:
                    layers[k].append(dim(rgb, lvl))
        for k, hue, t0 in fading:
            layers[k].append(dim(hue_rgb(hue), 1 - (now - t0) / self.FADE))
        out = {}
        for k, cols in layers.items():
            rgb = tuple(max(c[i] for c in cols) for i in range(3))  # brightest of every layer
            if any(rgb):
                out[kbd.KEYMAP[k]] = tuple(round(c) for c in rgb)
        # lit and held keys show their own colour on top, unmixed with passing patterns
        if sticky:
            out[kbd.KEYMAP[sticky[0]]] = dim(hue_rgb(sticky[1]), 1)
        for k, hue in held.items():
            out[kbd.KEYMAP[k]] = dim(hue_rgb(hue), 1)
        return out


class BreatheScroll:
    """Each press makes its key breathe in and out a few times, and sends bands of
    the same colour scrolling away from it in every direction: columns of light sweep
    left and right, rows sweep up and down, out to the edges of the board.
    "rainbow" gives each press the next preset colour."""

    name = "breathe-scroll"
    title = "Breathe & Scroll"
    subtitle = "Each pressed key breathes, and bands of its colour scroll away in every direction"
    reactive = True
    colour_choices = list(PRESET_RGB) + ["rainbow"]
    default_colour = "rainbow"
    params = [("breath", "Breath speed", 0.3, 2, 0.8, 0.1), ("breaths", "Breaths", 1, 6, 3, 1),
              ("speed", "Scroll speed", 4, 30, 12.0, 1), ("width", "Band width", 1, 5, 2.0, 0.5)]

    SPAN = 16.0  # board width, keys

    def __init__(self, colour="rainbow", breath=0.8, breaths=3, speed=12.0, width=2.0):
        self.colour, self.breath, self.breaths = colour, breath, int(breaths)
        self.speed, self.width = speed, width
        self.next_colour = 0
        self.presses = []  # (key, rgb, time pressed)
        self.lock = threading.Lock()

    def press(self, key, now):
        if key not in kbd.POS:
            return
        if self.colour in PRESET_RGB:
            rgb = PRESET_RGB[self.colour]
        else:
            rgb = list(PRESET_RGB.values())[self.next_colour % len(PRESET_RGB)]
            self.next_colour += 1
        with self.lock:
            self.presses = [p for p in self.presses if p[0] != key]  # pressing again restarts it
            self.presses.append((key, rgb, now))
            del self.presses[:-12]

    def active(self):
        return bool(self.presses)

    def frame(self, now):
        with self.lock:
            life = max(self.breaths / self.breath, (self.SPAN + self.width) / self.speed)
            self.presses = [p for p in self.presses if now - p[2] < life]
            presses = list(self.presses)
        out = {}
        for key, rgb, t0 in presses:
            age = now - t0
            layer = {}
            # the bands: columns scroll left and right, rows scroll up and down
            travelled = age * self.speed
            if travelled < self.SPAN + self.width * 2:
                ox, oy = kbd.POS[key]
                for k, (x, y) in kbd.POS.items():
                    lvl = 0.0
                    for d in (abs(x - ox), abs(y - oy)):
                        behind = travelled - d  # distance behind the band's front
                        if 0 <= behind <= self.width * 2:
                            lvl = max(lvl, smooth(1 - abs(behind - self.width) / self.width))
                    if lvl > 0:
                        layer[k] = lvl
            # the key itself breathes, each breath a little softer than the last
            cycles = age * self.breath
            if cycles < self.breaths:
                breathe = 0.5 - 0.5 * math.cos(2 * math.pi * cycles)
                layer[key] = max(layer.get(key, 0.0), breathe * (1 - 0.5 * cycles / self.breaths))
            for k, lvl in layer.items():
                slot = kbd.KEYMAP[k]
                c = dim(rgb, lvl)
                out[slot] = tuple(max(a, b) for a, b in zip(out.get(slot, (0, 0, 0)), c))
        return {s: c for s, c in out.items() if any(c)}


class PictureScroll:
    """A rainbow picture scrolls slowly across the board. Press two keys apart from each
    other at once and a beam shoots from each towards the point halfway between them.
    Where they meet they join into one bar of light, which turns by `angle` degrees and
    then splits in two, the halves flying apart along the new direction.
    A single press just flashes its key."""

    name = "picture-scroll"
    title = "Picture Scroll"
    subtitle = "A picture scrolls across the board; press two keys at once and their beams meet, turn and split"
    reactive = True
    default_colour = (255, 255, 255)
    colour_label = "Beam colour"
    params = [("scroll", "Scroll speed", 0, 3, 0.6, 0.1), ("picture", "Picture brightness", 0, 1, 0.35, 0.05),
              ("speed", "Beam speed", 3, 25, 9.0, 1), ("length", "Beam length", 1, 5, 2.5, 0.5),
              ("angle", "Turn by (degrees)", -180, 180, 50.0, 5)]

    PAIR = 0.2     # seconds between two presses that still count as "at once"
    APART = 2.0    # keys two presses must be apart to pair up
    TURN = 0.6     # seconds the joined bar takes to turn
    WIDTH = 0.8    # beam thickness, keys
    FLASH = 0.3    # seconds a single press flashes

    def __init__(self, colour=default_colour, scroll=0.6, picture=0.35, speed=9.0, length=2.5, angle=50.0):
        self.colour, self.scroll, self.picture = colour, scroll, picture
        self.speed, self.length, self.angle = speed, length, angle
        self.clock, self.last = 0.0, None
        self.recent = []   # (key, time) of presses still waiting for a partner
        self.flashes = {}  # key -> time pressed
        self.shots = []    # (pos a, pos b, time fired)
        self.lock = threading.Lock()

    def press(self, key, now):
        if key not in kbd.POS:
            return
        pos = kbd.POS[key]
        with self.lock:
            self.recent = [r for r in self.recent if now - r[1] < self.PAIR]
            partner = next((r for r in reversed(self.recent)
                            if math.dist(kbd.POS[r[0]], pos) >= self.APART), None)
            if partner:
                self.recent.remove(partner)
                self.shots.append((kbd.POS[partner[0]], pos, now))
                del self.shots[:-6]
            else:
                self.recent.append((key, now))
            self.flashes[key] = now

    def active(self):
        return True

    def shot_segments(self, a, b, age):
        """The lit segments of one shot at this age, and how bright they are; None once it's gone."""
        half = math.dist(a, b) / 2
        mid = lerp(a, b, 0.5)
        bar = min(self.length, half)       # half-length of the joined bar
        meet = half / self.speed           # time for the beams to reach the middle
        if age < meet:                     # 1: the two beams race towards the middle
            p = age / meet
            back = max(p - bar / half, 0.0)
            return [(lerp(a, mid, back), lerp(a, mid, p)), (lerp(b, mid, back), lerp(b, mid, p))], 1.0, 0.0
        theta = math.atan2(b[1] - a[1], b[0] - a[0])
        age -= meet
        if age < self.TURN:                # 2: joined into one bar, turning about the middle
            theta += math.radians(self.angle) * smooth(age / self.TURN)
            u = (math.cos(theta), math.sin(theta))
            ends = [(mid[0] + s * bar * u[0], mid[1] + s * bar * u[1]) for s in (-1, 1)]
            return [tuple(ends)], 1.0, math.exp(-age * 6)  # white flash as they meet
        theta += math.radians(self.angle)  # 3: split, the halves flying apart along the new line
        u = (math.cos(theta), math.sin(theta))
        out = (age - self.TURN) * self.speed
        if out > 18:
            return None
        segs = [((mid[0] + s * out * u[0], mid[1] + s * out * u[1]),
                 (mid[0] + s * (out + bar) * u[0], mid[1] + s * (out + bar) * u[1])) for s in (-1, 1)]
        return segs, 1 - smooth(out / 12), 0.0

    def frame(self, now):
        if self.last is not None:
            self.clock += (now - self.last) * self.scroll
        self.last = now
        with self.lock:
            self.flashes = {k: t for k, t in self.flashes.items() if now - t < self.FLASH}
            live = [(s, self.shot_segments(s[0], s[1], now - s[2])) for s in self.shots]
            self.shots = [s for s, segs in live if segs]
            live = [segs for _, segs in live if segs]
            flashes = dict(self.flashes)
        out = {}
        for key, (x, y) in kbd.POS.items():
            # the picture: diagonal rainbow bands sliding left, with a soft ripple of light
            hue = x * 0.045 - y * 0.03 + self.clock * 0.08
            shade = 0.6 + 0.4 * math.sin(x * 0.7 + y * 0.9 - self.clock * 1.5)
            rgb = dim(hue_rgb(hue), self.picture * shade)
            lvl, white = 0.0, 0.0
            for segs, fade, flash in live:
                for p, q in segs:
                    hit = smooth(1 - seg_dist((x, y), p, q) / self.WIDTH) * fade
                    if hit > lvl:
                        lvl, white = hit, flash
            if key in flashes:
                lvl = max(lvl, 1 - (now - flashes[key]) / self.FLASH)
            if lvl > 0.01:
                rgb = mix(rgb, mix(self.colour, WHITE, white), lvl)
            out[kbd.KEYMAP[key]] = tuple(round(c) for c in rgb)
        return {s: c for s, c in out.items() if any(c)}


BLACK = (0, 0, 0)


def flip(rows):
    return [r[::-1] for r in rows]


def sprite_keys(rows, palette, left, top, blend=True):
    """{key: (rgb, coverage)} for a text-art sprite whose left edge is `left` keys across and
    whose first line sits on keyboard row `top`; '.' is see-through. Without `blend` each pixel
    lights just the one key nearest to it, which keeps thin, gappy shapes crisp."""
    out = {}
    if not blend:
        for r, line in enumerate(rows):
            if not 0 <= top + r < len(kbd.LAYOUT):
                continue
            for i, ch in enumerate(line):
                if ch == ".":
                    continue
                px = left + i + 0.5
                key = min((k for k, *_ in kbd.LAYOUT[top + r]), key=lambda k: abs(kbd.POS[k][0] - px))
                if abs(kbd.POS[key][0] - px) < 0.75:  # nothing there: the pixel is off the board
                    out[key] = (palette[ch], 1.0)
        return out
    for key, (x, y) in kbd.POS.items():
        r = int(y) - top
        if not 0 <= r < len(rows):
            continue
        # each key is one unit wide; blend the sprite pixels it overlaps for smooth motion
        u = x - left
        acc, cover = [0.0, 0.0, 0.0], 0.0
        for i in range(math.floor(u - 0.5), math.floor(u + 0.5) + 1):
            if 0 <= i < len(rows[r]) and rows[r][i] != ".":
                part = min(u + 0.5, i + 1) - max(u - 0.5, i)
                if part > 0:
                    rgb = palette[rows[r][i]]
                    acc = [a + c * part for a, c in zip(acc, rgb)]
                    cover += part
        if cover > 0.05:
            out[key] = (tuple(a / cover for a in acc), min(cover, 1.0))
    return out


class House:
    """Shared machinery for the Hogwarts house effects: an element glowing in the house colour,
    the house animal crossing the board every few seconds, and spell sparks on key presses
    (a press also summons the animal if it isn't already out)."""

    reactive = True
    colour_label = "House colour"
    params = [("speed", "Animal speed", 2, 12, 5.0, 0.5), ("every", "Seconds between passes", 0, 20, 4.0, 1),
              ("ambient", "Element brightness", 0, 1, 0.5, 0.05)]

    ACCENT = WHITE  # the house's second colour: sparks and the animal
    TOP = 0         # keyboard row the sprite's first line sits on
    SPARK = 0.6     # seconds a spell spark lasts

    def __init__(self, colour=None, speed=5.0, every=4.0, ambient=0.5):
        self.colour = colour or self.default_colour
        self.speed, self.every, self.ambient = speed, every, ambient
        self.clock, self.last = 0.0, None
        self.walk = None        # (start time, direction) of the current pass
        self.rest_from = -1e9   # when the last pass ended
        self.backwards = True   # alternate directions, starting left to right
        self.sparks = []        # (x, y, time)
        self.lock = threading.Lock()

    # --- to override ---------------------------------------------------------------------
    def element(self, x, y, t):
        """Background colour of the key at (x, y)."""
        return dim(self.colour, self.ambient)

    def sprite(self, t):
        """(rows of text, {char: rgb}) for the animal facing right; '.' is see-through."""
        raise NotImplementedError

    # --- shared --------------------------------------------------------------------------
    def press(self, key, now):
        if key in kbd.POS:
            with self.lock:
                self.sparks.append((*kbd.POS[key], now))
                del self.sparks[:-12]
                if not self.walk:
                    self.start_pass(now)

    def start_pass(self, now):
        self.backwards = not self.backwards
        self.walk = (now, -1 if self.backwards else 1)

    def active(self):
        return True

    def animal(self, now):
        """{key: (rgb, coverage)} for the animal this frame."""
        with self.lock:
            if not self.walk and now - self.rest_from >= self.every:
                self.start_pass(now)
            if not self.walk:
                return {}
            start, direction = self.walk
        rows, palette = self.sprite(now)
        w = max(len(r) for r in rows)
        travelled = (now - start) * self.speed
        if travelled > 16 + w:
            with self.lock:
                self.walk, self.rest_from = None, now
            return {}
        if direction < 0:
            rows = flip([r.ljust(w, ".") for r in rows])
            left = 16 - travelled
        else:
            left = travelled - w
        return sprite_keys(rows, palette, left, self.TOP)

    def frame(self, now):
        if self.last is not None:
            self.clock += now - self.last
        self.last = now
        t = self.clock
        with self.lock:
            self.sparks = [s for s in self.sparks if now - s[2] < self.SPARK]
            sparks = list(self.sparks)
        beast = self.animal(now)
        out = {}
        for key, (x, y) in kbd.POS.items():
            rgb = self.element(x, y, t)
            for sx, sy, st in sparks:  # a ring of the accent colour spreading from the key
                age = (now - st) / self.SPARK
                ring = smooth(1 - abs(math.dist((x, y), (sx, sy)) - age * 2.5) / 0.7) * (1 - age)
                if (x, y) == (sx, sy):
                    ring = max(ring, 1 - age)
                rgb = mix(rgb, mix(self.ACCENT, WHITE, 0.3), ring)
            if key in beast:
                colour, cover = beast[key]
                rgb = mix(rgb, colour, cover)
            out[kbd.KEYMAP[key]] = tuple(round(min(max(c, 0), 255)) for c in rgb)
        return {s: c for s, c in out.items() if any(c)}


class Gryffindor(House):
    """A warm scarlet glow rises gently up the board while a golden lion prowls across it."""

    name = "gryffindor"
    title = "Gryffindor"
    subtitle = "A soft scarlet glow and a golden lion prowling across; every key press casts a spark"
    default_colour = (255, 18, 0)
    ACCENT = (255, 165, 0)
    PALETTE = {"#": (255, 160, 0), "l": (255, 215, 90), "M": (150, 30, 0), "m": (225, 75, 0),
               "e": (25, 0, 0), "n": (100, 20, 0), "T": (150, 30, 0)}
    STEP = [  # two walking poses: tufted tail, sunlit back, full mane, face, nose, four legs
        ["..........mMm.",
         "T........Mmlel",
         ".#llllllllMmln",
         "..########Mm#.",
         "..#M....#M....",
         "..#M....#M...."],
        ["..........mMm.",
         "T........Mmlel",
         ".#llllllllMmln",
         "..########Mm#.",
         "...#M..#M.....",
         "..#..M#..M...."],
    ]

    def sprite(self, t):
        return self.STEP[int(t * self.speed * 0.8) % 2], self.PALETTE

    def element(self, x, y, t):
        # embers glowing softly, a little warmer towards the bottom
        wave = 0.5 + 0.5 * math.sin(y * 0.9 + t * 1.1 + 0.9 * math.sin(x * 0.5 + t * 0.5))
        return dim(mix(dim(self.colour, 0.3), self.colour, wave), self.ambient * (0.4 + 0.08 * y) * (0.6 + 0.4 * wave))


class Slytherin(House):
    """Emerald water ripples under the keys while a silver serpent slithers through it."""

    name = "slytherin"
    title = "Slytherin"
    subtitle = "Emerald water and a silver serpent slithering across; every key press casts a spark"
    default_colour = (0, 210, 70)
    ACCENT = (185, 205, 215)
    LENGTH = 9.0  # keys from head to tail

    def element(self, x, y, t):
        wave = 0.5 + 0.5 * math.sin(x * 0.55 - t * 1.3 + 1.4 * math.sin(y * 0.8 + t * 0.6))
        glint = smooth((math.sin(x * 3.7 + y * 5.3 + t * 2.1) * math.sin(x * 1.9 - t * 1.7) - 0.82) * 6)
        rgb = mix(dim(self.colour, 0.3), self.colour, wave)
        return dim(mix(rgb, self.ACCENT, 0.7 * glint), self.ambient * (0.55 + 0.45 * wave))

    def animal(self, now):
        # the serpent is drawn as a curve rather than a sprite, so it can really slither
        with self.lock:
            if not self.walk and now - self.rest_from >= self.every:
                self.start_pass(now)
            if not self.walk:
                return {}
            start, direction = self.walk
        travelled = (now - start) * self.speed
        if travelled > 16 + self.LENGTH + 1:
            with self.lock:
                self.walk, self.rest_from = None, now
            return {}
        head = travelled - 0.5 if direction > 0 else 16 - travelled
        body = []  # points from the head back to the tail
        for i in range(31):
            s = i / 30 * self.LENGTH
            px = head - direction * s
            py = 2.6 + 1.7 * math.sin(s * 0.75 - (now - start) * 5) * min(1.0, s / 1.5 + 0.3)
            body.append((px, py, s))
        out = {}
        flick = (now * 3) % 1 < 0.35  # the tongue darts out now and then
        tongue = (head + direction * 1.0, body[0][1])
        for key, (x, y) in kbd.POS.items():
            best = None
            for (ax, ay, s), (bx, by, _) in zip(body, body[1:]):
                d = seg_dist((x, y), (ax, ay), (bx, by))
                thick = 0.95 - 0.45 * s / self.LENGTH  # tapers to the tail
                if d < thick and (best is None or d / thick < best[0]):
                    best = (d / thick, s)
            if best:
                near, s = best
                scales = 0.3 * (s % 2 > 1)  # bands of brighter silver down the body
                colour = mix(self.ACCENT, WHITE, 0.6 if s < 0.8 else scales)
                out[key] = (colour, smooth(1.5 - near))
            elif flick and math.dist((x, y), tongue) < 0.6:
                out[key] = ((255, 0, 40), 0.9)
        return out


class Ravenclaw(House):
    """A calm blue sky drifts by while a bronze eagle flies across, beating its wings."""

    name = "ravenclaw"
    title = "Ravenclaw"
    subtitle = "A calm blue sky and a bronze eagle flying across; every key press casts a spark"
    default_colour = (0, 45, 255)
    ACCENT = (230, 110, 30)
    PALETTE = {"#": (230, 110, 30), "d": (130, 50, 8), "l": (255, 170, 90), "w": (255, 245, 230),
               "e": (30, 10, 0), "b": (255, 195, 0)}
    UP = ["...dd#........",
          "....d##l......",
          ".....d##l..we.",
          "dd#########wwb",
          "..............",
          ".............."]
    LEVEL = ["..............",
             "..............",
             "..dd###ll..we.",
             "dd#########wwb",
             "..............",
             ".............."]
    DOWN = ["..............",
            "..............",
            "......##...we.",
            "dd#########wwb",
            "....d##l......",
            "...dd#........"]
    FLAP = [UP, LEVEL, DOWN, LEVEL]  # dark-tipped wings, white head, eye, golden beak

    def sprite(self, t):
        return self.FLAP[int(t * 6) % 4], self.PALETTE

    def element(self, x, y, t):
        # soft bands of air drifting slowly across
        wave = 0.5 + 0.5 * math.sin(x * 0.45 - t * 0.9 + 0.6 * math.sin(y * 1.1 + t * 0.3))
        return dim(mix(dim(self.colour, 0.3), self.colour, wave), self.ambient * 0.8 * (0.55 + 0.45 * wave))


class Hufflepuff(House):
    """Warm golden earth shifts slowly while a black-and-white badger trots across."""

    name = "hufflepuff"
    title = "Hufflepuff"
    subtitle = "Warm golden earth and a badger trotting across; every key press casts a spark"
    default_colour = (255, 185, 0)
    ACCENT = BLACK
    TOP = 2
    PALETTE = {"#": BLACK, "g": (70, 70, 75), "w": WHITE}
    TROT = [  # grizzled grey back, black body, white crown, black eye stripe, white snout
        ["...gggggggg...",
         ".g#########ww.",
         "###########w#w",
         ".##.##....##.#"],
        ["...gggggggg...",
         ".g#########ww.",
         "###########w#w",
         "##.##....##.#."],
    ]

    def sprite(self, t):
        return self.TROT[int(t * self.speed * 0.8) % 2], self.PALETTE

    def element(self, x, y, t):
        # slow, gently curving layers of earth
        wave = 0.5 + 0.5 * math.sin(y * 1.3 + 0.5 * math.sin(x * 0.35 + t * 0.25) + t * 0.2)
        return dim(mix(dim(self.colour, 0.45), self.colour, wave), self.ambient * 1.2 * (0.6 + 0.4 * wave))


def steer(heading, pos, target, rate, dt):
    """Turn `heading` towards `target` by at most `rate` radians a second.
    Returns the new heading and how far off course it still is."""
    want = math.atan2(target[1] - pos[1], target[0] - pos[0])
    off = (want - heading + math.pi) % (2 * math.pi) - math.pi
    turn = max(-rate * dt, min(rate * dt, off))
    return heading + turn, off - turn


def on_board(x, y, margin=0.0):
    return min(max(x, 0.5 - margin), 15.5 + margin), min(max(y, -margin), 5 + margin)


def random_spot():
    return random.uniform(0.5, 15.5), random.uniform(0, 5)


class SpiderCrawl:
    """A spider scuttles about the board on eight legs, stopping now and then, and
    leaves a fading silk thread behind it. Press a key and it turns and shoots a web
    at it; the web bursts where it lands, spins and pulls back. Now and then, when it
    stops, it shoots one on its own."""

    name = "spider-crawl"
    title = "Spider"
    subtitle = "A spider scuttles about trailing silk; press a key and it shoots a web at it"
    reactive = True
    default_colour = (255, 50, 20)
    colour_label = "Spider colour"
    params = [("speed", "Crawl speed", 1, 8, 3.0, 0.5), ("size", "Spider size", 0.6, 1.6, 1.0, 0.1),
              ("trail", "Silk trail", 0, 4, 1.5, 0.5), ("web", "Web size", 2, 7, 3.5, 0.5)]

    LEGS = (0.6, 1.15, 1.8, 2.4)  # leg angles from the heading on each side, radians, front to back
    SHOOT_CHANCE = 0.35           # chance it shoots a web of its own accord when it stops

    def __init__(self, colour=default_colour, speed=3.0, size=1.0, trail=1.5, web=3.5):
        self.colour, self.speed, self.size, self.trail = colour, speed, size, trail
        self.pos, self.heading = random_spot(), random.uniform(0, 2 * math.pi)
        self.target, self.rest = random_spot(), 0.0
        self.gait, self.silk, self.last = 0.0, [], None
        self.webs = WebShooter(size=web, spokes=6)  # draws the shots; we add them ourselves
        self.lock = threading.Lock()

    def shoot(self, at):
        """Turn to face `at` and shoot a web there, standing still until it's pulled back."""
        x, y = self.pos
        self.heading = math.atan2(at[1] - y, at[0] - x)
        s = self.size
        mouth = (x + 0.55 * s * math.cos(self.heading), y + 0.55 * s * math.sin(self.heading))
        with self.webs.lock:
            self.webs.shots.append([mouth, at, random.uniform(0, 2 * math.pi), self.web_colour(), 0.0])
            del self.webs.shots[:-self.webs.MAX_SHOTS]
        self.rest = sum(self.webs.PHASES)

    def web_colour(self):
        return mix(self.colour, WHITE, 0.75)

    def press(self, key, now):
        if key in kbd.POS:
            with self.lock:
                self.shoot(kbd.POS[key])

    def active(self):
        return True

    def walk(self, dt, now):
        if self.rest > 0:
            self.rest -= dt
            return
        if math.dist(self.pos, self.target) < 0.3:  # arrived: pause, then head somewhere new
            self.target, self.rest = random_spot(), random.uniform(0.2, 1.4)
            if random.random() < self.SHOOT_CHANCE:
                spot = random_spot()
                if math.dist(spot, self.pos) > 4:  # only worth shooting a fair way off
                    self.shoot(spot)
            return
        self.heading, off = steer(self.heading, self.pos, self.target, 5, dt)
        step = self.speed * max(0.25, math.cos(off)) * dt
        self.pos = on_board(self.pos[0] + math.cos(self.heading) * step,
                            self.pos[1] + math.sin(self.heading) * step, 0.3)
        self.gait += step * 2.4  # legs cycle with distance covered, so they stop when it stops
        if self.trail > 0:
            self.silk.append((self.pos, now))

    def frame(self, now):
        dt = 0.0 if self.last is None else min(now - self.last, 0.1)
        self.last = now
        with self.lock:
            self.walk(dt, now)
            self.silk = [(p, t) for p, t in self.silk if now - t < self.trail]
            (x, y), heading, gait, silk = self.pos, self.heading, self.gait, list(self.silk)
        s, hx, hy = self.size, math.cos(heading), math.sin(heading)
        abdomen, head = (x - 0.5 * s * hx, y - 0.5 * s * hy), (x + 0.55 * s * hx, y + 0.55 * s * hy)
        legs = []
        for side in (-1, 1):
            for i, a in enumerate(self.LEGS):
                # alternate legs swing in opposite phase, like a real walking gait
                ang = heading + side * (a + 0.3 * math.sin(gait + i * math.pi / 2 + (side > 0) * math.pi))
                d = (math.cos(ang), math.sin(ang))
                legs.append(((x + 0.4 * s * d[0], y + 0.4 * s * d[1]), (x + 1.7 * s * d[0], y + 1.7 * s * d[1])))
        silk_rgb, eye_rgb = mix(self.colour, WHITE, 0.75), mix(self.colour, WHITE, 0.4)
        out = self.webs.frame(now)  # webs underneath, the spider drawn over them
        for key, pos in kbd.POS.items():
            body = smooth(1.25 - math.dist(pos, abdomen) / (0.75 * s))
            eyes = smooth(1.1 - math.dist(pos, head) / (0.55 * s))
            leg = max(0.6 * smooth(1 - seg_dist(pos, a, b) / 0.5) for a, b in legs)
            thread = max((0.35 * (1 - (now - t) / self.trail) * smooth(1 - math.dist(pos, p) / 0.55)
                          for p, t in silk), default=0.0)
            level, rgb = max((body, self.colour), (eyes, eye_rgb), (leg, self.colour), (thread, silk_rgb),
                             key=lambda lr: lr[0])
            if level > 0.01:
                slot, rgb = kbd.KEYMAP[key], dim(rgb, level)
                web = out.get(slot)
                out[slot] = rgb if web is None or level > 0.5 else tuple(map(max, rgb, web))
        return out


class WhiteWebSpider(SpiderCrawl):
    """The same spider, but its webs are pure white whatever colour the spider is."""

    name = "white-web-spider"
    title = "Spider (White Web)"
    subtitle = "A spider scuttles about; press a key and it shoots a white web at it"

    def web_colour(self):
        return WHITE


class Snake:
    """A snake slithers around the board. Each key you press drops a piece of food
    there; the snake goes after the nearest one and grows a little with every bite,
    then slowly slims back down."""

    name = "snake"
    title = "Snake"
    subtitle = "A snake slithers around; press keys to drop food and watch it grow"
    reactive = True
    default_colour = (40, 255, 80)
    colour_label = "Snake colour"
    params = [("speed", "Speed", 2, 12, 5.0, 0.5), ("length", "Length", 3, 14, 6, 1)]

    FOOD_TIME = 8.0  # seconds before uneaten food disappears
    SPACING = 0.25   # distance between remembered body points, keys

    def __init__(self, colour=default_colour, speed=5.0, length=6):
        self.colour, self.speed, self.length = colour, speed, int(length)
        self.head, self.heading = random_spot(), random.uniform(0, 2 * math.pi)
        self.target, self.body, self.food = random_spot(), [], []
        self.growth, self.clock, self.last = 0.0, 0.0, None
        self.lock = threading.Lock()

    def press(self, key, now):
        if key in kbd.POS:
            with self.lock:
                self.food.append((kbd.POS[key], now))

    def active(self):
        return True

    def slither(self, dt, now):
        self.food = [(p, t) for p, t in self.food if now - t < self.FOOD_TIME]
        if self.food:
            target = min((p for p, _ in self.food), key=lambda p: math.dist(p, self.head))
        else:
            if math.dist(self.head, self.target) < 0.6:
                self.target = random_spot()
            target = self.target
        self.heading, _ = steer(self.heading, self.head, target, 3.5, dt)
        self.clock += dt * self.speed
        wiggle = self.heading + 0.5 * math.sin(self.clock * 1.6)
        step = self.speed * dt
        self.head = on_board(self.head[0] + math.cos(wiggle) * step, self.head[1] + math.sin(wiggle) * step, 0.2)
        eaten = [f for f in self.food if math.dist(f[0], self.head) < 0.7]
        self.food = [f for f in self.food if f not in eaten]
        self.growth = max(0.0, self.growth + 2 * len(eaten) - 0.25 * dt)
        if not self.body or math.dist(self.body[0], self.head) >= self.SPACING:
            self.body.insert(0, self.head)
        del self.body[int((self.length + self.growth) / self.SPACING) + 1:]

    def frame(self, now):
        dt = 0.0 if self.last is None else min(now - self.last, 0.1)
        self.last = now
        with self.lock:
            self.slither(dt, now)
            body, food, head = [self.head] + self.body, list(self.food), self.head
        h, s, v = colorsys.rgb_to_hsv(*(c / 255 for c in self.colour))
        food_rgb = tuple(c * 255 for c in colorsys.hsv_to_rgb((h + 0.5) % 1.0, max(s, 0.6), 1.0))
        n = max(len(body) - 1, 1)
        out = {}
        for key, pos in kbd.POS.items():
            level, i = max((smooth(1 - math.dist(pos, p) / 0.6), -i) for i, p in enumerate(body))
            level *= 1 - 0.65 * -i / n  # fades towards the tail
            rgb = mix(self.colour, WHITE, 0.35 * smooth(1 - math.dist(pos, head) / 0.8))
            for p, t in food:
                age = now - t
                bite = smooth(1 - math.dist(pos, p) / 0.5) * (0.7 + 0.3 * math.sin(age * 6)) \
                    * min(1.0, (self.FOOD_TIME - age) / 2)  # blinks, and fades out at the end
                if bite > level:
                    level, rgb = bite, food_rgb
            if level > 0.01:
                out[kbd.KEYMAP[key]] = dim(rgb, level)
        return out


class Fireflies:
    """Fireflies drift lazily over the board, each blinking on its own rhythm.
    A key press startles a few new ones out of that key; they fly off and fade."""

    name = "fireflies"
    title = "Fireflies"
    subtitle = "Fireflies drift and blink over the board; key presses startle new ones out"
    reactive = True
    default_colour = (190, 255, 40)
    colour_label = "Glow colour"
    params = [("count", "Fireflies", 2, 20, 8, 1), ("drift", "Drift speed", 0.2, 2, 0.6, 0.1),
              ("blink", "Blink rate", 0.2, 2, 0.7, 0.1)]

    BURST_LIFE = 3.0  # seconds a startled firefly lives

    def __init__(self, colour=default_colour, count=8, drift=0.6, blink=0.7):
        self.colour, self.count, self.drift, self.blink = colour, int(count), drift, blink
        self.flies = []  # [x, y, vx, vy, phase, rate, born or None for the resident ones]
        self.last = None
        self.lock = threading.Lock()

    def press(self, key, now):
        if key in kbd.POS:
            x, y = kbd.POS[key]
            with self.lock:
                for _ in range(3):
                    a = random.uniform(0, 2 * math.pi)
                    v = random.uniform(2.5, 4.5)
                    self.flies.append([x, y, v * math.cos(a), v * math.sin(a), 0.0, 1.0, now])

    def active(self):
        return True

    def frame(self, now):
        dt = 0.0 if self.last is None else min(now - self.last, 0.1)
        self.last = now
        with self.lock:
            self.flies = [f for f in self.flies if f[6] is None or now - f[6] < self.BURST_LIFE]
            resident = [f for f in self.flies if f[6] is None]
            for f in resident[self.count:]:
                self.flies.remove(f)
            for _ in range(self.count - len(resident)):
                self.flies.append([*random_spot(), 0.0, 0.0, random.uniform(0, 2 * math.pi),
                                   random.uniform(0.7, 1.3), None])
            for f in self.flies:
                if f[6] is None:  # wander: random nudges, gently damped
                    f[2] += random.gauss(0, 1) * 3 * dt
                    f[3] += random.gauss(0, 1) * 3 * dt
                damp = math.exp(-dt * (1.0 if f[6] is None else 1.8))
                f[2], f[3] = f[2] * damp, f[3] * damp
                f[0] += f[2] * self.drift * dt
                f[1] += f[3] * self.drift * dt
                if not 0.3 <= f[0] <= 15.7:
                    f[2] = math.copysign(abs(f[2]), 8 - f[0])
                if not -0.3 <= f[1] <= 5.3:
                    f[3] = math.copysign(abs(f[3]), 2.5 - f[1])
            flies = []
            for x, y, _, _, phase, rate, born in self.flies:
                if born is None:
                    glow = smooth((math.sin(2 * math.pi * self.blink * rate * now + phase) - 0.2) / 0.8)
                else:
                    glow = 1 - (now - born) / self.BURST_LIFE
                flies.append(((x, y), glow))
        out = {}
        for key, pos in kbd.POS.items():
            level = max((g * smooth(1 - math.dist(pos, p) / 0.85) for p, g in flies), default=0.0)
            if level > 0.01:
                out[kbd.KEYMAP[key]] = dim(mix(self.colour, WHITE, 0.3 * level), level)
        return out


class Jellyfish:
    """Glowing jellyfish swim up the board: each bell squeezes to push itself upward, then
    relaxes and glides, its tentacles trailing and swaying behind. They drift off the top
    and new ones rise from below. A key press releases a small jellyfish from that key."""

    name = "jellyfish"
    title = "Jellyfish"
    subtitle = "Glowing jellyfish pulse their way up the board; key presses release little ones"
    reactive = True
    default_colour = (170, 70, 255)
    colour_label = "Glow colour"
    params = [("count", "Jellyfish", 1, 4, 2, 1), ("speed", "Swim speed", 0.3, 2.5, 1.0, 0.1),
              ("size", "Size", 0.7, 1.4, 1.0, 0.1)]

    TENTACLES = (-0.8, -0.27, 0.27, 0.8)  # where they hang from, as a fraction of the bell width
    SQUEEZE = 0.35                         # fraction of each pulse spent squeezing
    MAX_BABIES = 4

    def __init__(self, colour=default_colour, count=2, speed=1.0, size=1.0):
        self.colour, self.count, self.speed, self.size = colour, int(count), speed, size
        h, s, v = colorsys.rgb_to_hsv(*(c / 255 for c in colour))
        self.hsv = (h, s, max(v, 0.6))
        # [x, y, size, phase, rate, tint, baby]; y is the bell's bottom edge
        self.jellies = [self.spawn(6 + 3 * i) for i in range(self.count)]
        for i, j in enumerate(self.jellies):  # spread them across the board to start
            j[0] = (i + 0.5) * 15 / self.count + random.uniform(-1, 1)
        self.clock, self.last = 0.0, None
        self.lock = threading.Lock()

    def spawn(self, y=None, x=None, size=None, baby=False):
        tint = colorsys.hsv_to_rgb((self.hsv[0] + random.uniform(-0.07, 0.07)) % 1, *self.hsv[1:])
        return [random.uniform(2, 14) if x is None else x,
                random.uniform(6.5, 8) if y is None else y,
                (size or random.uniform(0.85, 1.1)) * self.size,
                random.random(), random.uniform(0.7, 1.0), tuple(c * 255 for c in tint), baby]

    def press(self, key, now):
        if key in kbd.POS:
            x, y = kbd.POS[key]
            with self.lock:
                babies = [j for j in self.jellies if j[6]]
                if len(babies) >= self.MAX_BABIES:
                    self.jellies.remove(babies[0])
                baby = self.spawn(y + 0.4, x, 0.65, baby=True)
                baby[3] = 0.0  # starts with a squeeze, so it shoots out of the key
                self.jellies.append(baby)

    def active(self):
        return True

    def squeeze(self, j):
        """How tightly the bell is squeezed right now, 0 (relaxed) to 1."""
        p = (self.clock * j[4] + j[3]) % 1
        return math.sin(math.pi * p / self.SQUEEZE) if p < self.SQUEEZE else 0.0

    def swim(self, dt):
        for j in self.jellies:
            # fast while squeezing, gliding to a crawl in between
            j[1] -= dt * j[4] * (0.35 + 2.4 * self.squeeze(j)) * j[2]
            j[0] += dt * 0.25 * math.sin(self.clock * 0.4 + j[3] * 6)
        gone = [j for j in self.jellies if j[1] + 3.2 * j[2] < -0.6]  # tentacle tips off the top
        for j in gone:
            self.jellies.remove(j)
            if not j[6]:
                self.jellies.append(self.spawn())

    def level(self, pos, j, sq):
        x, y, s = j[0], j[1], j[2]
        px, py = pos
        w = 1.9 * s * (1 - 0.3 * sq)  # the bell narrows and stretches as it squeezes
        h = 1.2 * s * (1 + 0.25 * sq)
        bell = 0.0
        if py <= y + 0.3:
            r = math.hypot((px - x) / w, (py - y) / h)
            bell = smooth((1.05 - r) / 0.45)
        tentacle = 0.0
        depth = py - y
        length = 3.0 * s * (1 + 0.15 * sq)
        if 0 < depth < length:
            for i, off in enumerate(self.TENTACLES):
                # a wave travels down each tentacle, swinging wider towards the tip
                tx = x + off * w + 0.45 * (depth / length) * math.sin(self.clock * 2.5 - depth * 1.6 + i * 1.3)
                tentacle = max(tentacle, 0.6 * (1 - depth / length) * smooth(1 - abs(px - tx) / 0.6))
        return bell, tentacle

    def frame(self, now):
        dt = 0.0 if self.last is None else min(now - self.last, 0.1) * self.speed
        self.last = now
        with self.lock:
            self.clock += dt
            self.swim(dt)
            jellies = [(list(j), self.squeeze(j)) for j in self.jellies]
        out = {}
        for key, pos in kbd.POS.items():
            rgb = (0.0, 0.0, 0.0)
            for j, sq in jellies:
                bell, tentacle = self.level(pos, j, sq)
                # the bell flares brighter and whiter with each squeeze
                glow = dim(mix(j[5], WHITE, 0.15 + 0.35 * sq * bell), bell * (0.75 + 0.25 * sq))
                trail = dim(j[5], tentacle)
                rgb = tuple(min(255, a + max(b, c)) for a, b, c in zip(rgb, glow, trail))  # overlaps add up
            if max(rgb) > 2:
                out[kbd.KEYMAP[key]] = tuple(round(c) for c in rgb)
        return out


# effects in the order and groups the app shows them
EFFECT_GROUPS = {
    "Spiders & webs": (SpiderCrawl, WhiteWebSpider, SpiderWeb, WebShooter),
    "Creatures": (Jellyfish, Snake, Fireflies),
    "Nature": (WaterRipple, Fire, Aurora),
    "Typing": (Afterglow, TypingTempo),
    "Light shows": (DigitalRain, LaserGrid, MixedKeys, BreatheScroll, PictureScroll),
    "Hogwarts houses": (Gryffindor, Slytherin, Ravenclaw, Hufflepuff),
}
EFFECTS = {e.name: e for group in EFFECT_GROUPS.values() for e in group}


class Animator(threading.Thread):
    """Streams effect frames to the keyboard, only when the picture changes."""

    def __init__(self, effect, fps=30, on_error=None):
        super().__init__(daemon=True)
        self.effect, self.fps, self.on_error = effect, fps, on_error
        self.stopped = threading.Event()
        self.wake = threading.Event()
        self.listener = KeyListener(self.press, on_error, self.release)
        self.current = {}  # last frame sent (slot -> rgb), for on-screen previews

    def press(self, key):
        self.effect.press(key, time.monotonic())
        self.wake.set()

    def release(self, key):
        if hasattr(self.effect, "release"):  # only effects that care about held keys
            self.effect.release(key, time.monotonic())
            self.wake.set()

    def stop(self):
        self.stopped.set()
        self.wake.set()
        self.listener.stop()
        self.join(2)

    def run(self):
        if self.effect.reactive:
            self.listener.start()
        while not self.stopped.is_set():
            try:
                with kbd.Keyboard() as k:
                    k.begin_custom()
                    last = None
                    while not self.stopped.is_set():
                        t = time.monotonic()
                        frame = self.effect.frame(t)
                        if frame != last:
                            k.frame(frame)
                            last = self.current = frame
                        if not self.effect.active() and not frame:
                            self.wake.wait()   # idle: sleep until a key press
                            self.wake.clear()
                        else:
                            time.sleep(max(0, 1 / self.fps - (time.monotonic() - t)))
            except (kbd.DeviceError, OSError) as e:
                if self.on_error:
                    self.on_error(str(e))
                self.stopped.wait(2)  # keyboard unplugged or switching modes; retry


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("effect", choices=EFFECTS)
    ap.add_argument("-c", "--colour", help="RRGGBB, or a preset name for web-shooter")
    for cls in EFFECTS.values():
        for attr, label, lo, hi, default, step in cls.params:
            if not any(a.dest == attr for a in ap._actions):
                ap.add_argument(f"--{attr}", type=float, help=f"{label} ({lo}-{hi})")
    args = ap.parse_args()
    cls = EFFECTS[args.effect]
    opts = {attr: (int if step == 1 and isinstance(default, int) else float)(getattr(args, attr))
            for attr, _, _, _, default, step in cls.params if getattr(args, attr) is not None}
    colour = args.colour or cls.default_colour
    if isinstance(colour, str) and not hasattr(cls, "colour_choices"):
        colour = kbd.parse_rgb(colour)
    anim = Animator(cls(colour, **opts),
                    on_error=lambda m: print(m, file=sys.stderr))
    anim.start()
    print("Running; type on the AK820. Ctrl-C to stop.")
    try:
        while anim.is_alive():
            anim.join(0.5)
    except KeyboardInterrupt:
        anim.stop()


if __name__ == "__main__":
    main()
