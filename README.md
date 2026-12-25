<div align="center">

<img src="brand/readme-hero.png" alt="AK820 Control" width="820">

# AK820 Control

**Open, native lighting & RGB control for the AJAZZ AK820 MAX mechanical keyboard.**
No vendor software, no bloatware — just the keyboard talking its own protocol.

[![Platforms](https://img.shields.io/badge/platforms-Linux%20%7C%20Windows%20%7C%20macOS-6b7280)](#install)
[![License](https://img.shields.io/badge/license-GPL--2.0-blue)](LICENSE)
[![Build](https://img.shields.io/github/actions/workflow/status/prasantsh/ak820-control/build.yml)](../../actions)
[![Status](https://img.shields.io/badge/status-unofficial-c65b7c)](#disclaimer)

</div>

> [!NOTE]
> **Unofficial project.** AK820 Control is not affiliated with, endorsed by, or supported
> by AJAZZ. It is a community tool built by reverse-engineering the keyboard's lighting
> protocol. See [CREDITS.md](CREDITS.md).

---

## What it does

- 🎨 **16 built-in lighting effects** — static, breathing, spectrum, ripple, starry, rain,
  windmill, kaleidoscope, cross, sine, and more, each with brightness, speed and colour.
- 🌈 **Full per-key RGB** — paint any key any colour; click-and-drag across the board.
- ⚡ **Keypress-reactive effects** — animated water ripples, digital rain, fire, aurora and
  others that respond to what you type (over USB / 2.4 GHz).
- 🔋 **Live battery readout** — including over Bluetooth.
- 🖥️ **A proper Linux GUI** *(GTK4 / libadwaita)* **and a scriptable CLI** on every platform.
- 🔌 **Wired, 2.4 GHz wireless, and Bluetooth LE** all supported.

## Platform support

| | Command-line (`ak820ctl`) | Graphical app |
|---|:---:|:---:|
| **Linux** | ✅ | ✅ (GTK4) |
| **Windows** | ✅ (prebuilt `.exe`) | — |
| **macOS** | ✅ | — |

> Per-key and keypress-reactive lighting require USB or the 2.4 GHz dongle. Over Bluetooth
> the built-in effects and battery readout work; per-key mode is firmware-limited.
> The graphical app is Linux-only today — a cross-platform GUI is on the roadmap.

## Install

### Windows / macOS (command-line)

Download the latest `ak820ctl` binary from the
[**Releases**](../../releases) page (built automatically by CI), then run it from a
terminal — no Python needed:

```sh
ak820ctl list
ak820ctl effect rain -c cyan
```

Prefer to run from source? `pip install hidapi` and `python ak820ctl.py …`.

### Linux

```sh
git clone https://github.com/prasantsh/ak820-control
cd ak820-control
./install.sh        # installs the GUI + CLI for your user; adds a udev rule (asks for sudo once)
```

Then launch **AK820 Control** from your app menu, or use the CLI directly:

```sh
ak820ctl list
```

The udev rule ([`70-ajazz-ak820.rules`](70-ajazz-ak820.rules)) grants the logged-in user
access to the keyboard's HID interfaces — no root needed for day-to-day use.

## Usage (CLI)

```sh
ak820ctl list                              # show every effect, colour and key name
ak820ctl battery                           # print battery percentage
ak820ctl effect breathing -b 4 -s 2 -c magenta   # effect, brightness 0-4, speed 0-4, colour
ak820ctl effect spectrum                   # effects that cycle colour ignore -c
ak820ctl custom all=101010 w=ff0000 a=ff0000 s=ff0000 d=ff0000   # per-key colours (RRGGBB)
ak820ctl off                               # all LEDs off
ak820ctl --device /dev/hidraw3 battery     # target a specific node (Linux)
```

## How it works

The keyboard exposes a vendor HID interface (USB `1a2c:a036`, dongle `1a2c:8fff`,
usage page `0xFF02`). AK820 Control sends 64-byte output reports framed as
`AA 55 CC 33 <cmd> <payload…>`. On Linux it writes to `/dev/hidraw*` directly; on
Windows and macOS it uses [hidapi](https://github.com/libusb/hidapi). Over Bluetooth LE
the same packets go to the vendor GATT service `0xAE40` (characteristic `0xAE41`) via
BlueZ, with battery from the standard Battery Service `0x2A19`.

See [CREDITS.md](CREDITS.md) for the upstream protocol work this builds on.

## Build the binary yourself

```sh
pip install hidapi pyinstaller
pyinstaller ak820ctl.spec      # produces dist/ak820ctl(.exe)
```

CI builds and publishes the Windows and macOS binaries on every tagged release
(see [`.github/workflows/build.yml`](.github/workflows/build.yml)).

## Contributing

Issues and pull requests welcome — especially reports from other AK820 variants and
firmware revisions. Please keep the unofficial, non-affiliated framing intact.

## License

GPL-2.0-or-later. Derived from
[arafatamim/OpenRGBAK820Plugin](https://github.com/arafatamim/OpenRGBAK820Plugin).
See [LICENSE](LICENSE) and [CREDITS.md](CREDITS.md).

<a name="disclaimer"></a>
---

<sub>AK820 Control is an independent project and is **not affiliated with or endorsed by AJAZZ**.
"AJAZZ" and "AK820" are trademarks of their respective owners, used here only to identify
compatible hardware. Built by [Prasant Shrestha](https://shresthaprasant.com.np).</sub>
