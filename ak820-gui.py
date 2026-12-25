#!/usr/bin/env python3
"""AK820 Control: GTK4/libadwaita front end for ak820ctl, laid out like the AJAZZ driver."""
import colorsys
import json
import os
import string
import sys
import threading

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("GdkPixbuf", "2.0")
gi.require_foreign("cairo")
import cairo  # noqa: E402
from gi.repository import Adw, Gdk, GdkPixbuf, GLib, Gtk  # noqa: E402

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)
import ak820ctl as kbd  # noqa: E402
import ak820fx as fx  # noqa: E402

APP_ID = "io.github.ak820ctl"
ASSETS = os.path.join(HERE, "assets")
CONFIG_DIR = os.path.join(GLib.get_user_config_dir(), "ak820ctl")
STATE_FILE = os.path.join(CONFIG_DIR, "state.json")

EFFECT_LABELS = {
    "static": "Static", "breathing": "Breathing", "spectrum": "Spectrum",
    "ripple-lr": "Ripples ↔", "starry": "Starry Dots", "ripple-ud": "Ripples ↕",
    "ejection": "Ejection", "kaleidoscope": "Kaleidoscope", "cross": "Cross",
    "key-breathing": "Key Breathing", "picture-scroll": "Picture Scroll",
    "top-bottom": "Top & Bottom", "rain": "Rain", "windmill": "Windmill",
    "sine": "Sine Wave", "horse": "Galloping Horse",
}
SWATCHES = {
    "red": "#ff2a2a", "green": "#2aff5a", "blue": "#2a5aff", "yellow": "#ffe62a",
    "magenta": "#ff2ad4", "cyan": "#2ae6ff", "white": "#ffffff",
    "rainbow": "conic-gradient(#f33,#fd3,#3f6,#3df,#36f,#f3d,#f33)",
}
NAV = [  # page, icon, label
    ("lighting", "display-brightness-symbolic", "Lighting"),
    ("animated", "media-playback-start-symbolic", "Effects"),
    ("custom", "input-keyboard-symbolic", "Custom"),
    ("device", "emblem-system-symbolic", "Device"),
]

# One palette per AK820 MAX colourway; the window takes on the look of the keyboard you own.
STYLES = {
    "rose": dict(
        name="Rose Dusk", image="styles/rose.png", scheme="dark",
        accent="#eba3c0", accent_bg="#c46f93", accent_lo="#7d3f5c", accent_hi="#f6c4d8", accent_fg="#ffffff",
        win_bg="#0d0a0c", view_bg="#120d10", popover="#1c1318",
        bg="#070607 0%, #110c0f 45%, #24141c 78%, #3a1f2c 100%", glow="#b5627f",
        text="#e9dde3", ink="#f1e3ea", sub="#a88c99", muted="#8d7c85", hint="#8f7d86",
        nav_hover="#d9bfcb", tile_text="#cdbcc5", title="#d99ab5", ghost_text="#e3cfd9",
        surface="#ffffff", shade="#000000"),
    "mono": dict(
        name="Mono Fade", image="styles/mono.png", scheme="dark",
        accent="#d6dae0", accent_bg="#8b9099", accent_lo="#3b3e44", accent_hi="#f2f4f7", accent_fg="#0b0c0d",
        win_bg="#08090a", view_bg="#0d0e10", popover="#17181a",
        bg="#040404 0%, #0d0e0f 45%, #1b1c1e 78%, #2e3033 100%", glow="#9aa0a8",
        text="#e4e6e9", ink="#f4f5f7", sub="#9a9ea5", muted="#7d8189", hint="#80848b",
        nav_hover="#d0d3d8", tile_text="#c9ccd1", title="#b9bec6", ghost_text="#dfe2e6",
        surface="#ffffff", shade="#000000"),
    "matcha": dict(
        name="Matcha", image="styles/matcha.png", scheme="dark",
        accent="#b7dc5a", accent_bg="#7fae2e", accent_lo="#2f4a16", accent_hi="#d9f29a", accent_fg="#0c1206",
        win_bg="#070a06", view_bg="#0b1009", popover="#141c10",
        bg="#050705 0%, #0b100a 45%, #18240f 78%, #2c4316 100%", glow="#8fc23a",
        text="#e2ead6", ink="#eef5e1", sub="#93a27f", muted="#7b8a6b", hint="#7f8c70",
        nav_hover="#cfe2b0", tile_text="#c6d3b4", title="#a9cf5c", ghost_text="#dbe6c8",
        surface="#ffffff", shade="#000000"),
    "lavender": dict(
        name="Lavender Mist", image="styles/lavender.png", scheme="light",
        accent="#7c68c4", accent_bg="#8e7ccf", accent_lo="#8fb3d6", accent_hi="#5b4aa3", accent_fg="#ffffff",
        win_bg="#f3f1f9", view_bg="#f7f6fb", popover="#ffffff",
        bg="#fbfaff 0%, #f1eefa 45%, #e6e1f6 78%, #d8e6f3 100%", glow="#a99ae0",
        text="#3b3452", ink="#2c2542", sub="#7d7598", muted="#857da0", hint="#857e9c",
        nav_hover="#4a3f78", tile_text="#4d4568", title="#7c68c4", ghost_text="#4a4266",
        surface="#7c68c4", shade="#ffffff"),
    "graphite": dict(
        name="Graphite Yellow", image="styles/graphite.png", scheme="dark",
        accent="#f2c614", accent_bg="#e3b70c", accent_lo="#6b5704", accent_hi="#ffe066", accent_fg="#141204",
        win_bg="#0b0b0c", view_bg="#111113", popover="#1a1a1d",
        bg="#060607 0%, #111214 45%, #1d1e21 78%, #2b2c30 100%", glow="#c9a20f",
        text="#e7e7e9", ink="#f5f5f6", sub="#a2a3a8", muted="#83848a", hint="#86878d",
        nav_hover="#f3e3a0", tile_text="#d0d1d5", title="#f2c614", ghost_text="#e2e3e6",
        surface="#ffffff", shade="#000000"),
    "frost": dict(
        name="Frost Blue", image="styles/frost.png", scheme="light",
        accent="#2f5f9a", accent_bg="#6f9fd4", accent_lo="#1d3557", accent_hi="#1d3557", accent_fg="#ffffff",
        win_bg="#f2f6fb", view_bg="#f7f9fc", popover="#ffffff",
        bg="#fbfcfe 0%, #f1f5fb 45%, #e3ecf7 78%, #cfdff1 100%", glow="#9dbde3",
        text="#1f2a3d", ink="#142033", sub="#6b7a90", muted="#75839a", hint="#7a879b",
        nav_hover="#1d3557", tile_text="#33435c", title="#2f5f9a", ghost_text="#2c3b52",
        surface="#2f5f9a", shade="#ffffff"),
}

CSS = """
@define-color accent_bg_color $accent_bg;
@define-color accent_color $accent;
@define-color accent_fg_color $accent_fg;
@define-color window_bg_color $win_bg;
@define-color view_bg_color $view_bg;
@define-color headerbar_bg_color transparent;
@define-color card_bg_color alpha($surface, 0.035);
@define-color popover_bg_color $popover;
@define-color dialog_bg_color $popover;

window.ak820 {
  background: radial-gradient(ellipse at 85% 110%, alpha($glow, 0.45), transparent 60%),
              linear-gradient(155deg, $bg);
  color: $text;
}
window.ak820 headerbar { background: transparent; box-shadow: none; border: none; }

.sidebar { background: alpha($shade, 0.45); border-right: 1px solid alpha($accent, 0.12); padding: 14px 8px; }
.nav { min-width: 64px; padding: 10px 4px; border-radius: 12px; background: transparent;
       color: $muted; font-size: 0.78em; font-weight: 600; }
.nav:hover { background: alpha($accent, 0.08); color: $nav_hover; }
.nav:checked { background: linear-gradient(160deg, alpha($accent_bg, 0.35), alpha($accent_bg, 0.10));
               color: $accent_hi; box-shadow: inset 3px 0 $accent; }

.title-main { font-size: 1.25em; font-weight: 800; letter-spacing: 3px; color: $ink; }
.title-sub { font-size: 0.8em; letter-spacing: 2px; color: $sub; }
.battery { padding: 4px 12px; border-radius: 999px; background: alpha($accent, 0.12);
           color: $accent_hi; font-weight: 700; font-size: 0.85em; }

.kb-stage { background: radial-gradient(ellipse at 50% 60%, alpha($accent_bg, 0.18), transparent 70%); }

.panel { background: alpha($surface, 0.045); border: 1px solid alpha($accent, 0.14);
         border-radius: 16px; padding: 18px 20px; }
.panel-title { font-size: 0.78em; font-weight: 800; letter-spacing: 2px; color: $title; }
.hint { color: $hint; font-size: 0.85em; }
.group-title { margin-top: 8px; font-size: 0.85em; font-weight: 700; color: $sub; }

.tile { padding: 9px 14px; border-radius: 10px; background: alpha($surface, 0.06);
        color: $tile_text; font-weight: 600; border: 1px solid transparent; }
.tile:hover { background: alpha($accent, 0.12); }
.tile:checked { background: linear-gradient(135deg, $accent_bg, $accent_lo); color: $accent_fg;
                border-color: alpha($accent_hi, 0.35); box-shadow: 0 0 14px alpha($accent_bg, 0.45); }

.swatch { min-width: 30px; min-height: 30px; padding: 0; border-radius: 999px;
          border: 2px solid alpha($text, 0.14); }
.swatch:checked { border: 3px solid $accent_hi; box-shadow: 0 0 10px alpha($accent, 0.7); }

.style-card { padding: 8px; border-radius: 14px; background: alpha($surface, 0.05);
              border: 2px solid transparent; color: $tile_text; font-weight: 600; }
.style-card:hover { background: alpha($accent, 0.10); }
.style-card:checked { border-color: $accent; background: alpha($accent, 0.14); color: $ink;
                      box-shadow: 0 0 14px alpha($accent_bg, 0.35); }

scale trough { background: alpha($text, 0.12); }
scale highlight { background: linear-gradient(90deg, $accent_lo, $accent); }
scale slider { background: $accent_hi; box-shadow: 0 0 8px alpha($accent, 0.6); }
switch:checked { background: $accent_bg; }
button.pink { background: linear-gradient(135deg, $accent_bg, $accent_lo); color: $accent_fg; font-weight: 700;
              border-radius: 10px; padding: 8px 18px; }
button.pink:hover { background: linear-gradient(135deg, $accent, $accent_bg); }
button.ghost { background: alpha($surface, 0.07); border-radius: 10px; padding: 8px 16px; color: $ghost_text; }
dropdown > button { background: alpha($surface, 0.07); border-radius: 10px; }
"""
SWATCH_CSS = "".join(f".sw-{n} {{ background: {v}; }}" for n, v in SWATCHES.items())


def hex_of(rgb):
    return "#%02x%02x%02x" % tuple(rgb)


def load_state():
    try:
        with open(STATE_FILE) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


class Device:
    """Opens the keyboard per operation so replugging or switching modes just works."""

    def __init__(self, on_error):
        self.lock = threading.Lock()
        self.on_error = on_error

    def run(self, fn, done=None):
        def work():
            try:
                with self.lock, kbd.Keyboard() as k:
                    result = fn(k)
            except (kbd.DeviceError, OSError) as e:
                GLib.idle_add(self.on_error, str(e))
                return
            if done:
                GLib.idle_add(done, result)
        threading.Thread(target=work, daemon=True).start()


class KeyboardView(Gtk.DrawingArea):
    """The driver's keyboard picture, backlit with whatever colours `colours()` returns."""

    MAP_W, MAP_H = 1000, 433  # keys.json coordinates; photos may be any multiple of this

    def __init__(self, colours, on_key=None):
        super().__init__(hexpand=True, content_height=290)
        self.colours, self.on_key = colours, on_key
        self.set_style(STYLES["rose"])
        with open(os.path.join(ASSETS, "keys.json")) as f:
            self.rects = json.load(f)
        self.hover = None
        self.interactive = False
        self.set_draw_func(self.draw)

        motion = Gtk.EventControllerMotion()
        motion.connect("motion", lambda c, x, y: self.set_hover(self.key_at(x, y)))
        motion.connect("leave", lambda c: self.set_hover(None))
        self.add_controller(motion)
        drag = Gtk.GestureDrag(button=0)  # click or drag across keys to paint
        drag.connect("drag-begin", self.drag_begin)
        drag.connect("drag-update", self.drag_update)
        self.add_controller(drag)

    def set_style(self, style):
        """Show another colourway; every photo is aligned to the same key map."""
        self.img = GdkPixbuf.Pixbuf.new_from_file(os.path.join(ASSETS, style["image"]))
        self.cache = None
        self.outline = tuple(int(style["accent"][i:i + 2], 16) / 255 for i in (1, 3, 5))
        self.queue_draw()

    def geometry(self):
        w, h = self.get_width(), self.get_height()
        s = min(w / self.MAP_W, h / self.MAP_H) * 0.96
        return s, (w - self.MAP_W * s) / 2, (h - self.MAP_H * s) / 2

    def key_at(self, x, y):
        s, ox, oy = self.geometry()
        x, y = (x - ox) / s, (y - oy) / s
        for key, (x1, y1, x2, y2) in self.rects.items():
            if x1 <= x <= x2 and y1 <= y <= y2:
                return key
        return None

    def set_hover(self, key):
        if self.interactive and key != self.hover:
            self.hover = key
            self.queue_draw()

    def drag_begin(self, gesture, x, y):
        self.drag_origin = (x, y)
        self.drag_button = gesture.get_current_button()
        self.paint_at(x, y)

    def drag_update(self, gesture, dx, dy):
        self.paint_at(self.drag_origin[0] + dx, self.drag_origin[1] + dy)

    def paint_at(self, x, y):
        key = self.key_at(x, y)
        if self.interactive and key and self.on_key:
            self.on_key(key, self.drag_button == 3)

    @staticmethod
    def rounded(cr, x, y, w, h, r):
        cr.new_sub_path()
        cr.arc(x + w - r, y + r, r, -1.5708, 0)
        cr.arc(x + w - r, y + h - r, r, 0, 1.5708)
        cr.arc(x + r, y + h - r, r, 1.5708, 3.1416)
        cr.arc(x + r, y + r, r, 3.1416, 4.7124)
        cr.close_path()

    def photo(self, width):
        """The photo shrunk to its on-screen size once, instead of on every animation frame."""
        if not self.cache or self.cache.get_width() != width:
            width = max(1, min(width, self.img.get_width()))
            height = round(width * self.img.get_height() / self.img.get_width())
            small = self.img.scale_simple(width, height, GdkPixbuf.InterpType.HYPER)
            self.cache = cairo.ImageSurface(cairo.FORMAT_ARGB32, width, height)
            cr = cairo.Context(self.cache)
            Gdk.cairo_set_source_pixbuf(cr, small, 0, 0)
            cr.paint()
        return self.cache

    def draw(self, area, cr, w, h):
        s, ox, oy = self.geometry()
        cr.save()
        cr.translate(ox, oy)
        cr.scale(s, s)
        cr.save()
        photo = self.photo(round(self.MAP_W * s * self.get_scale_factor()))
        k = self.MAP_W / photo.get_width()
        cr.scale(k, k)
        cr.set_source_surface(photo, 0, 0)
        cr.paint()  # the AK820 MAX photo, unlit
        cr.restore()
        for key, rgb in self.colours().items():
            x1, y1, x2, y2 = self.rects[key]
            k = (y2 - y1) / 34  # glow sizes are tuned for a 34 px tall key
            r, g, b = (c / 255 for c in rgb)
            lit = max(r, g, b)  # dim frames fade back to the bare keycap
            if lit < 0.02:
                continue
            cr.set_operator(cairo.OPERATOR_SCREEN)
            for grow, alpha in ((5, 0.18), (2, 0.35)):  # soft glow around the key
                gk = grow * k
                self.rounded(cr, x1 - gk, y1 - gk, x2 - x1 + 2 * gk, y2 - y1 + 2 * gk, (6 + grow) * k)
                cr.set_source_rgba(r, g, b, alpha)
                cr.fill()
            # tint the cap itself so the colour reads true on the pastel keycaps
            self.rounded(cr, x1, y1, x2 - x1, y2 - y1, 5 * k)
            cr.set_operator(cairo.OPERATOR_OVER)
            cr.set_source_rgba(r / lit * 0.85, g / lit * 0.85, b / lit * 0.85, 0.72 * lit)
            cr.fill_preserve()
            cr.set_operator(cairo.OPERATOR_SCREEN)
            cr.set_source_rgba(r, g, b, 0.45)
            cr.fill()
        cr.set_operator(cairo.OPERATOR_OVER)
        if self.interactive and self.hover:
            x1, y1, x2, y2 = self.rects[self.hover]
            self.rounded(cr, x1 - 1, y1 - 1, x2 - x1 + 2, y2 - y1 + 2, 6)
            cr.set_source_rgba(*self.outline, 0.95)
            cr.set_line_width(2 / s)
            cr.stroke()
        cr.restore()


class Window(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="AJAZZ AK820 MAX", default_width=1180, default_height=780)
        self.add_css_class("ak820")
        self.css = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), self.css,
                                                  Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.state = load_state()
        self.dev = Device(self.toast)
        self.keys = {k: tuple(v) for k, v in self.state.get("keys", {}).items() if k in kbd.KEYMAP}
        self.animator = None
        self._busy = False
        self.slot_key = {v: k for k, v in kbd.KEYMAP.items()}

        # ---- sidebar ----------------------------------------------------------------------
        side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, css_classes=["sidebar"])
        self.mark = Gtk.Picture(can_shrink=True, margin_bottom=18)
        self.mark.set_size_request(40, 42)
        side.append(self.mark)
        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, vexpand=True)
        self.nav = {}
        first = None
        for page, icon, label in NAV:
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            box.append(Gtk.Image(icon_name=icon, pixel_size=22))
            box.append(Gtk.Label(label=label))
            b = Gtk.ToggleButton(child=box, css_classes=["nav"])
            if first:
                b.set_group(first)
            first = first or b
            b.connect("toggled", self.on_nav, page)
            side.append(b)
            self.nav[page] = b

        # ---- header -----------------------------------------------------------------------
        header = Adw.HeaderBar(show_title=False)
        titles = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER, margin_start=10)
        titles.append(Gtk.Label(label="AK820 MAX", xalign=0, css_classes=["title-main"]))
        titles.append(Gtk.Label(label="AJAZZ · KEYBOARD CONTROL", xalign=0, css_classes=["title-sub"]))
        header.pack_start(titles)
        self.battery = Gtk.Label(label="⚡ …", css_classes=["battery"], valign=Gtk.Align.CENTER)
        header.pack_end(self.battery)

        # ---- keyboard stage + pages -------------------------------------------------------
        self.kbview = KeyboardView(self.preview_colours, self.on_view_key)
        stage = Gtk.Box(css_classes=["kb-stage"], margin_start=24, margin_end=24)
        stage.append(self.kbview)

        self.toasts = Adw.ToastOverlay()
        self.stack.add_named(self.build_lighting(), "lighting")
        self.stack.add_named(self.build_animated(), "animated")
        self.stack.add_named(self.build_custom(), "custom")
        self.stack.add_named(self.build_device(), "device")

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)
        content.append(header)
        content.append(stage)
        content.append(Gtk.ScrolledWindow(child=self.stack, vexpand=True,
                                          hscrollbar_policy=Gtk.PolicyType.NEVER))
        root = Gtk.Box()
        root.append(Gtk.WindowHandle(child=side))
        root.append(content)
        self.toasts.set_child(root)
        self.set_content(self.toasts)

        self.apply_style(self.state.get("style"))
        page = self.state.get("page")
        self.nav[page if page in self.nav else "lighting"].set_active(True)

        active = self.state.get("fx", {}).get("active")
        if active in fx.EFFECTS:
            self.select_fx(active)

        self.connect("close-request", self.on_close)
        self.refresh_battery()
        GLib.timeout_add_seconds(60, self.refresh_battery)
        GLib.timeout_add(33, self.tick)

    # ---- helpers -------------------------------------------------------------------------
    def apply_style(self, name):
        """Re-skin the window to match the chosen AK820 MAX colourway."""
        name = name if name in STYLES else "rose"
        style = STYLES[name]
        self.css.load_from_string(string.Template(CSS).substitute(style) + SWATCH_CSS)
        Adw.StyleManager.get_default().set_color_scheme(
            Adw.ColorScheme.FORCE_LIGHT if style["scheme"] == "light" else Adw.ColorScheme.FORCE_DARK)
        self.mark.set_filename(os.path.join(ASSETS, "styles", f"{name}-mark.png"))
        self.kbview.set_style(style)
        if name in getattr(self, "style_cards", {}):
            self.style_cards[name].set_active(True)
        if self.state.get("style") != name:
            self.save(style=name)

    def toast(self, msg):
        now = GLib.get_monotonic_time()
        if msg == getattr(self, "_last_toast", None) and now - self._last_toast_t < 10_000_000:
            return
        self._last_toast, self._last_toast_t = msg, now
        self.toasts.add_toast(Adw.Toast(title=GLib.markup_escape_text(msg), timeout=4))

    def save(self, **kw):
        self.state.update(kw)
        try:
            os.makedirs(CONFIG_DIR, exist_ok=True)
            with open(STATE_FILE, "w") as f:
                json.dump(self.state, f, indent=1)
        except OSError as e:
            self.toast(f"Could not save settings: {e}")

    def panel(self, title, *children, hint=None):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, css_classes=["panel"])
        box.append(Gtk.Label(label=title.upper(), xalign=0, css_classes=["panel-title"]))
        for c in children:
            box.append(c)
        if hint:
            box.append(Gtk.Label(label=hint, xalign=0, wrap=True, css_classes=["hint"]))
        return box

    def page(self, *panels):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16, margin_top=8,
                      margin_bottom=24, margin_start=24, margin_end=24)
        for p in panels:
            box.append(p)
        return box

    def labelled(self, label, widget):
        row = Gtk.Box(spacing=16)
        row.append(Gtk.Label(label=label, xalign=0, width_chars=14))
        widget.set_hexpand(True)
        row.append(widget)
        return row

    def scale(self, lo, hi, value, step, on_change, marks=False):
        sc = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, lo, hi, step)
        sc.set_value(value)
        sc.set_digits(1 if step < 1 else 0)
        sc.set_draw_value(not marks)
        sc.set_value_pos(Gtk.PositionType.RIGHT)
        if marks:
            for i in range(int(lo), int(hi) + 1):
                sc.add_mark(i, Gtk.PositionType.BOTTOM, str(i))
        sc.connect("value-changed", lambda s: on_change())
        return sc

    def refresh_battery(self):
        def show(pct):
            self.battery.set_label(f"⚡ {pct}%" if pct is not None else "⚡ –")
            self.dev_battery.set_label(f"{pct}%" if pct is not None else "unknown")
        self.dev.run(lambda k: k.battery(timeout=1.0), show)
        return True

    def tick(self):
        if self.animator or self.kbview.interactive:
            self.kbview.queue_draw()
        return True

    def on_nav(self, button, page):
        if not button.get_active():
            return
        self.stack.set_visible_child_name(page)
        self.kbview.interactive = page == "custom"
        self.kbview.hover = None
        self.kbview.queue_draw()
        self.save(page=page)

    def preview_colours(self):
        """What the keyboard picture should show right now."""
        if self.stack.get_visible_child_name() == "custom" or (
                not self.animator and self.state.get("lights") == "custom"):
            return self.keys
        if self.animator:
            return {self.slot_key[s]: rgb for s, rgb in self.animator.current.items() if s in self.slot_key}
        name, colour = self.state.get("effect", "static"), self.state.get("colour", "rainbow")
        if colour == "rainbow" or not kbd.EFFECTS[name][2]:
            return {k: tuple(round(c * 255) for c in colorsys.hsv_to_rgb(x / 16, 0.85, 1))
                    for k, (x, y) in kbd.POS.items()}
        rgb = tuple(int(SWATCHES[colour][i:i + 2], 16) for i in (1, 3, 5))
        return {k: rgb for k in kbd.POS}

    def on_close(self, win):
        if self.animator:
            self.stop_animation()
            self.restore_lights(sync=True)
        return False

    # ---- lighting (built-in effects) -------------------------------------------------------
    def build_lighting(self):
        flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=8,
                           min_children_per_line=4, row_spacing=8, column_spacing=8, homogeneous=True)
        self.effect_tiles = {}
        first = None
        cur = self.state.get("effect", "static")
        for name in kbd.EFFECTS:
            t = Gtk.ToggleButton(label=EFFECT_LABELS[name], css_classes=["tile"])
            if first:
                t.set_group(first)
            first = first or t
            t.set_active(name == cur)
            t.connect("toggled", lambda b: b.get_active() and self.apply_effect())
            self.effect_tiles[name] = t
            flow.append(t)

        sw_box = Gtk.Box(spacing=10)
        self.swatches = {}
        first = None
        for n in kbd.COLOURS:
            b = Gtk.ToggleButton(css_classes=["swatch", f"sw-{n}"], tooltip_text=n.capitalize())
            if first:
                b.set_group(first)
            first = first or b
            self.swatches[n] = b
            sw_box.append(b)
        self.swatches[self.state.get("colour", "rainbow")].set_active(True)
        for b in self.swatches.values():
            b.connect("toggled", lambda b: b.get_active() and self.apply_effect())
        self.colour_row = self.labelled("Colour", sw_box)
        sw_box.set_hexpand(False)

        self.bright = self.scale(0, 4, self.state.get("brightness", 4), 1, self.apply_effect_debounced, True)
        self.speed = self.scale(0, 4, self.state.get("speed", 3), 1, self.apply_effect_debounced, True)
        self.speed_row = self.labelled("Speed", self.speed)
        self.update_effect_sensitivity()
        return self.page(
            self.panel("Lighting mode", flow,
                       hint="Built into the keyboard, so these keep running without this app."),
            self.panel("Settings", self.colour_row, self.labelled("Brightness", self.bright), self.speed_row))

    def current_effect(self):
        return next(n for n, t in self.effect_tiles.items() if t.get_active())

    def update_effect_sensitivity(self):
        _, has_speed, has_colour = kbd.EFFECTS[self.current_effect()]
        self.speed_row.set_sensitive(has_speed)
        self.colour_row.set_sensitive(has_colour)

    def apply_effect_debounced(self):
        if getattr(self, "_pending", None):
            GLib.source_remove(self._pending)
        self._pending = GLib.timeout_add(150, self._fire_effect)

    def _fire_effect(self):
        self._pending = None
        self.apply_effect()
        return False

    def effect_settings(self):
        colour = next(n for n, b in self.swatches.items() if b.get_active())
        return self.current_effect(), int(self.bright.get_value()), int(self.speed.get_value()), colour

    def apply_effect(self):
        self.update_effect_sensitivity()
        if self.animator:
            self.select_fx(None, restore=False)
        name, b, s, colour = self.effect_settings()
        self.save(effect=name, colour=colour, brightness=b, speed=s, lights="effect")
        self.dev.run(lambda k: k.effect(name, b, s, colour))
        self.kbview.queue_draw()

    def restore_lights(self, sync=False):
        """Put back what the keyboard showed before an animation: the effect or the custom layout."""
        if self.state.get("lights") == "custom":
            slots = {kbd.KEYMAP[k]: rgb for k, rgb in self.keys.items()}
            fn = lambda k: k.custom(slots)  # noqa: E731
        else:
            name, b, s, colour = self.effect_settings()
            fn = lambda k: k.effect(name, b, s, colour)  # noqa: E731
        if not sync:
            return self.dev.run(fn)
        try:  # the app is about to exit
            with kbd.Keyboard() as k:
                fn(k)
        except (kbd.DeviceError, OSError):
            pass

    # ---- animated (PC-driven) effects ----------------------------------------------------
    def build_animated(self):
        st = self.state.setdefault("fx", {})
        old = self.state.pop("ripple", None)
        if old and "water-ripple" not in st:  # settings from earlier versions
            st["water-ripple"] = {k: v for k, v in old.items() if k != "on"}

        flow = lambda: Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=5,  # noqa: E731
                                   min_children_per_line=3, row_spacing=8, column_spacing=8,
                                   homogeneous=True)
        tiles = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.fx_tiles = {}
        off = Gtk.ToggleButton(label="Off", css_classes=["tile"])
        off.set_active(True)
        off.connect("toggled", lambda b: b.get_active() and self.select_fx(None))
        row = flow()
        row.append(off)
        tiles.append(row)
        self.fx_tiles[None] = off
        self.fx_settings = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE)
        self.fx_settings.add_named(Gtk.Label(label="Pick an effect above to see its settings.",
                                             xalign=0, css_classes=["hint"]), "none")
        self.fx_controls = {}
        for group, classes in fx.EFFECT_GROUPS.items():
            tiles.append(Gtk.Label(label=group, xalign=0, css_classes=["group-title"]))
            row = flow()
            tiles.append(row)
            for cls in classes:
                name = cls.name
                t = Gtk.ToggleButton(label=cls.title, css_classes=["tile"], tooltip_text=cls.subtitle)
                t.set_group(off)
                t.connect("toggled", lambda b, n=name: b.get_active() and self.select_fx(n))
                row.append(t)
                self.fx_tiles[name] = t
                self.fx_settings.add_named(self.build_fx_settings(name, cls, st.get(name, {})), name)

        return self.page(
            self.panel("Animated effects", tiles,
                       hint="Drawn by this app and streamed to the keyboard, so they only run while "
                            "AK820 Control is open. Choosing a built-in lighting mode turns them off."),
            self.panel("Effect settings", self.fx_settings))

    def build_fx_settings(self, name, cls, saved):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.append(Gtk.Label(label=cls.subtitle, xalign=0, css_classes=["hint"]))
        choices = getattr(cls, "colour_choices", None)
        if choices:  # limited to the keyboard's preset colours
            labels = [("Cycle through all" if c == "rainbow" else c.capitalize()) for c in choices]
            btn = Gtk.DropDown(model=Gtk.StringList.new(labels))
            btn.choices = choices
            cur = saved.get("colour", cls.default_colour)
            btn.set_selected(choices.index(cur) if cur in choices else choices.index(cls.default_colour))
            btn.connect("notify::selected", lambda *a: self.update_fx(name))
        else:
            btn = Gtk.ColorDialogButton(dialog=Gtk.ColorDialog(with_alpha=False))
            rgba = Gdk.RGBA()
            rgba.parse(saved.get("colour", hex_of(cls.default_colour)))
            btn.set_rgba(rgba)
            btn.connect("notify::rgba", lambda *a: self.update_fx(name))
        box.append(self.labelled(getattr(cls, "colour_label", "Colour"), btn))
        btn.set_hexpand(False)
        scales = {}
        for attr, label, lo, hi, default, step in cls.params:
            scales[attr] = self.scale(lo, hi, saved.get(attr, default), step, lambda: self.update_fx(name))
            box.append(self.labelled(label, scales[attr]))
        self.fx_controls[name] = (btn, scales)
        return box

    def fx_params(self, name):
        btn, scales = self.fx_controls[name]
        if isinstance(btn, Gtk.DropDown):
            colour = btn.choices[btn.get_selected()]
        else:
            c = btn.get_rgba()
            colour = (round(c.red * 255), round(c.green * 255), round(c.blue * 255))
        return colour, {attr: s.get_value() for attr, s in scales.items()}

    def update_fx(self, name):
        colour, params = self.fx_params(name)
        self.state["fx"][name] = {"colour": colour if isinstance(colour, str) else hex_of(colour), **params}
        self.save()
        if self.animator and self.animator.effect.name == name:
            e = self.animator.effect
            e.colour = colour
            for attr, v in params.items():
                setattr(e, attr, int(v) if isinstance(getattr(e, attr), int) else v)

    def select_fx(self, name, restore=True):
        """Start the named animated effect; None turns animation off."""
        if self._busy:
            return
        self._busy = True
        self.fx_tiles[name].set_active(True)
        self._busy = False
        self.fx_settings.set_visible_child_name(name or "none")
        if self.animator and self.animator.effect.name == name:
            return
        self.stop_animation()
        if name:
            colour, params = self.fx_params(name)
            self.animator = fx.Animator(fx.EFFECTS[name](colour, **params),
                                        on_error=lambda m: GLib.idle_add(self.toast, m))
            self.animator.start()
        elif restore:
            self.restore_lights()
        self.save(fx={**self.state["fx"], "active": name})
        self.kbview.queue_draw()

    def stop_animation(self):
        if self.animator:
            self.animator.stop()
            self.animator = None

    # ---- custom per-key colours ------------------------------------------------------------
    def build_custom(self):
        self.paint = Gtk.ColorDialogButton(dialog=Gtk.ColorDialog(with_alpha=False))
        rgba = Gdk.RGBA()
        rgba.parse(self.state.get("paint", "#eba3c0"))
        self.paint.set_rgba(rgba)
        self.paint.connect("notify::rgba", lambda *a: self.save(paint=hex_of(self.paint_rgb())))

        fill = Gtk.Button(label="Fill all", css_classes=["ghost"])
        fill.connect("clicked", lambda b: self.set_keys({k: self.paint_rgb() for k in kbd.KEYMAP}))
        clear = Gtk.Button(label="Clear all", css_classes=["ghost"])
        clear.connect("clicked", lambda b: self.set_keys({}))
        self.live = Gtk.Switch(active=self.state.get("live", True), valign=Gtk.Align.CENTER)
        self.live.connect("notify::active", lambda s, _: self.save(live=s.get_active()))
        send = Gtk.Button(label="Apply to keyboard", css_classes=["pink"])
        send.connect("clicked", lambda b: self.send_keys())

        bar = Gtk.Box(spacing=10)
        bar.append(Gtk.Label(label="Paint colour"))
        bar.append(self.paint)
        bar.append(fill)
        bar.append(clear)
        bar.append(Gtk.Box(hexpand=True))
        bar.append(Gtk.Label(label="Live"))
        bar.append(self.live)
        bar.append(send)
        return self.page(self.panel(
            "Custom key colours", bar,
            hint="Click or drag across keys in the picture above to paint them; right-click to turn "
                 "keys off. Any colour works here."))

    def paint_rgb(self):
        c = self.paint.get_rgba()
        return (round(c.red * 255), round(c.green * 255), round(c.blue * 255))

    def on_view_key(self, key, erase):
        rgb = None if erase else self.paint_rgb()
        if self.keys.get(key) == rgb or (erase and key not in self.keys):
            return
        keys = dict(self.keys)
        if rgb and any(rgb):
            keys[key] = rgb
        else:
            keys.pop(key, None)
        self.set_keys(keys)

    def set_keys(self, keys):
        self.keys = keys
        self.save(keys={k: list(v) for k, v in keys.items()})
        self.kbview.queue_draw()
        if self.live.get_active():
            self.send_keys_debounced()

    def send_keys_debounced(self):
        if not getattr(self, "_keys_pending", None):
            self._keys_pending = GLib.timeout_add(40, self._fire_keys)

    def _fire_keys(self):
        self._keys_pending = None
        self.send_keys()
        return False

    def send_keys(self):
        if self.animator:
            self.select_fx(None, restore=False)  # the custom layout replaces the animation
        slots = {kbd.KEYMAP[k]: rgb for k, rgb in self.keys.items()}
        self.save(lights="custom")
        self.dev.run(lambda k: k.custom(slots))

    # ---- device ---------------------------------------------------------------------------
    def build_device(self):
        grid = Gtk.Grid(row_spacing=10, column_spacing=24)
        self.dev_battery = Gtk.Label(label="…", xalign=0)
        try:
            node = kbd.describe(kbd.find_node())
        except kbd.DeviceError:
            node = "not connected"
        rows = [("Keyboard", "AJAZZ AK820 MAX (Shinetek 1A2C:A036)"), ("Interface", node),
                ("Battery", self.dev_battery), ("Settings file", STATE_FILE)]
        for i, (k, v) in enumerate(rows):
            grid.attach(Gtk.Label(label=k, xalign=0, css_classes=["hint"]), 0, i, 1, 1)
            grid.attach(v if isinstance(v, Gtk.Widget) else Gtk.Label(label=v, xalign=0, selectable=True),
                        1, i, 1, 1)
        refresh = Gtk.Button(label="Refresh battery", css_classes=["ghost"], halign=Gtk.Align.START)
        refresh.connect("clicked", lambda b: self.refresh_battery())

        cards = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=len(STYLES),
                            min_children_per_line=2, row_spacing=10, column_spacing=10, homogeneous=True)
        self.style_cards = {}
        first = None
        for name, style in STYLES.items():
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            thumb = GdkPixbuf.Pixbuf.new_from_file_at_scale(os.path.join(ASSETS, style["image"]), 120, -1, True)
            box.append(Gtk.Picture(paintable=Gdk.Texture.new_for_pixbuf(thumb), can_shrink=True))
            box.append(Gtk.Label(label=style["name"]))
            b = Gtk.ToggleButton(child=box, css_classes=["style-card"])
            if first:
                b.set_group(first)
            first = first or b
            b.set_active(name == self.state.get("style", "rose"))
            b.connect("toggled", lambda b, n=name: b.get_active() and self.apply_style(n))
            self.style_cards[name] = b
            cards.append(b)

        return self.page(self.panel("Keyboard style", cards,
                                    hint="Pick the colourway of your AK820 MAX. The keyboard preview "
                                         "and the app's colours change to match."),
                         self.panel("Device", grid, refresh,
                                    hint="Lighting, colours and battery are supported. Key remapping "
                                         "and macros aren't available for this keyboard yet."))


class App(Adw.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID)

    def do_activate(self):
        win = self.props.active_window or Window(self)
        win.present()


if __name__ == "__main__":
    sys.exit(App().run(sys.argv))
