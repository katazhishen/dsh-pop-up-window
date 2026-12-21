#!/usr/bin/env python3
"""dsh-popup-cards —— Linux (X11 / GTK3) 卡片渲染器。

由插件进程这样调用：

    python3 -u -c "<本文件内容>" <base64(json payload)>

在 Ubuntu 等 X11 桌面右下角显示一张 DSH 风格的置顶卡片：
点卡片把 DSH 窗口切到前台并关闭；点 × 只关闭；切回 DSH 时自动关闭。

和 Windows 版一样是失败开放（fail-open）：拿不到前台窗口信息时卡片照常显示，
只是不做“DSH 在前台就静音”和自动关闭。没有 GTK 时退回 `notify-send`。
"""
import base64
import ctypes
import json
import math
import os
import subprocess
import sys
import time
import warnings

warnings.filterwarnings('ignore')


def trace(path, message):
    if not path:
        return
    try:
        with open(path, 'a', encoding='utf-8') as handle:
            handle.write(time.strftime('%Y-%m-%dT%H:%M:%S ') + message + '\n')
    except Exception:
        pass


def normalize(name):
    value = str(name or '').strip().lower()
    if value.endswith('.exe'):
        value = value[:-4]
    return value


def read_payload():
    try:
        raw = sys.argv[1] if len(sys.argv) > 1 else ''
        return json.loads(base64.b64decode(raw).decode('utf-8'))
    except Exception:
        return {}


class X11:
    """够用就好的 X11 探测：前台窗口、标题、进程名、按标题/进程找窗口、激活。"""

    def __init__(self):
        self.display = None
        self.root = 0
        self.atoms = {}
        self.XT = None
        if not os.environ.get('DISPLAY'):
            return
        try:
            self.X = ctypes.CDLL('libX11.so.6')
        except Exception:
            return
        self._bind()
        self.display = self.X.XOpenDisplay(None)
        if not self.display:
            return
        self.root = self.X.XDefaultRootWindow(self.display)

    def _bind(self):
        X = self.X
        X.XOpenDisplay.restype = ctypes.c_void_p
        X.XOpenDisplay.argtypes = [ctypes.c_char_p]
        X.XDefaultRootWindow.restype = ctypes.c_ulong
        X.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
        X.XInternAtom.restype = ctypes.c_ulong
        X.XInternAtom.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]
        X.XGetWindowProperty.argtypes = [
            ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_long, ctypes.c_long,
            ctypes.c_int, ctypes.c_ulong, ctypes.POINTER(ctypes.c_ulong),
            ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_ulong),
            ctypes.POINTER(ctypes.c_ulong), ctypes.POINTER(ctypes.c_void_p),
        ]
        X.XGetWindowProperty.restype = ctypes.c_int
        X.XFree.argtypes = [ctypes.c_void_p]
        X.XSendEvent.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int, ctypes.c_long, ctypes.c_void_p]
        X.XSendEvent.restype = ctypes.c_int
        X.XFlush.argtypes = [ctypes.c_void_p]
        X.XMapRaised.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
        X.XMapRaised.restype = ctypes.c_int
        X.XStringToKeysym.restype = ctypes.c_ulong
        X.XStringToKeysym.argtypes = [ctypes.c_char_p]
        X.XKeysymToKeycode.restype = ctypes.c_ubyte
        X.XKeysymToKeycode.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
        try:
            self.XT = ctypes.CDLL('libXtst.so.6')
            self.XT.XTestFakeKeyEvent.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_int, ctypes.c_ulong]
            self.XT.XTestFakeKeyEvent.restype = ctypes.c_int
        except Exception:
            self.XT = None

    def atom(self, name):
        if name not in self.atoms:
            self.atoms[name] = self.X.XInternAtom(self.display, name.encode('ascii'), 0)
        return self.atoms[name]

    def prop(self, win, name, req_type=0):
        actual = ctypes.c_ulong()
        fmt = ctypes.c_int()
        nitems = ctypes.c_ulong()
        rest = ctypes.c_ulong()
        data = ctypes.c_void_p()
        status = self.X.XGetWindowProperty(
            self.display, ctypes.c_ulong(win), self.atom(name), 0, 4096, 0,
            ctypes.c_ulong(req_type), ctypes.byref(actual), ctypes.byref(fmt),
            ctypes.byref(nitems), ctypes.byref(rest), ctypes.byref(data),
        )
        if status != 0 or not data.value:
            return None
        try:
            if fmt.value == 8:
                return ctypes.string_at(data.value, nitems.value)
            if fmt.value == 32:
                return [ctypes.c_ulong.from_address(data.value + 8 * i).value for i in range(nitems.value)]
            return None
        finally:
            self.X.XFree(data)

    def title(self, win):
        if not win:
            return ''
        value = self.prop(win, '_NET_WM_NAME', self.atom('UTF8_STRING'))
        if isinstance(value, bytes):
            return value.decode('utf-8', 'replace')
        value = self.prop(win, 'WM_NAME', self.atom('STRING'))
        if isinstance(value, bytes):
            return value.decode('utf-8', 'replace')
        return ''

    def process_name(self, win):
        if not win:
            return ''
        pid = self.prop(win, '_NET_WM_PID', self.atom('CARDINAL'))
        if not pid:
            return ''
        try:
            with open('/proc/%d/comm' % pid[0], encoding='utf-8') as handle:
                return handle.read().strip()
        except Exception:
            return ''

    def active_window(self):
        value = self.prop(self.root, '_NET_ACTIVE_WINDOW', self.atom('WINDOW'))
        return value[0] if value else 0

    def clients(self):
        value = self.prop(self.root, '_NET_CLIENT_LIST', self.atom('WINDOW'))
        return value or []

    def find_by_title(self, marker):
        for win in self.clients():
            title = self.title(win)
            if title == 'DeepSeek Harness' or (marker and marker in title):
                return win
        return 0

    def find_by_process(self, name):
        target = normalize(name)
        if not target:
            return 0
        for win in self.clients():
            if normalize(self.process_name(win)) == target:
                return win
        return 0

    def _client_message(self, win, message_type, data):
        class XClientMessageEvent(ctypes.Structure):
            _fields_ = [
                ('type', ctypes.c_int),
                ('serial', ctypes.c_ulong),
                ('send_event', ctypes.c_int),
                ('display', ctypes.c_void_p),
                ('window', ctypes.c_ulong),
                ('message_type', ctypes.c_ulong),
                ('format', ctypes.c_int),
                ('data', ctypes.c_long * 5),
            ]

        class XEvent(ctypes.Union):
            _fields_ = [('xclient', XClientMessageEvent), ('pad', ctypes.c_long * 24)]

        event = XEvent()
        event.xclient.type = 33  # ClientMessage
        event.xclient.serial = 0
        event.xclient.send_event = 1
        event.xclient.display = self.display
        event.xclient.window = win
        event.xclient.message_type = self.atom(message_type)
        event.xclient.format = 32
        for index, value in enumerate(data[:5]):
            event.xclient.data[index] = value
        self.X.XSendEvent(self.display, ctypes.c_ulong(self.root), 0, 0x180000, ctypes.byref(event))
        self.X.XFlush(self.display)

    def activate(self, win, wait_ms=600):
        if not win:
            return False
        self.X.XMapRaised(self.display, ctypes.c_ulong(win))
        # 先请求取消最小化，再请求激活（EWMH 标准路径，GNOME/Mutter 支持）。
        self._client_message(win, '_NET_WM_STATE', [0, self.atom('_NET_WM_STATE_HIDDEN'), 0, 2])
        self._client_message(win, '_NET_ACTIVE_WINDOW', [2, 0, 0, 0])
        self.X.XFlush(self.display)
        # 窗口管理器处理 _NET_ACTIVE_WINDOW 是异步的，等它真正生效再返回。
        deadline = time.monotonic() + wait_ms / 1000.0
        while time.monotonic() < deadline:
            if self.active_window() == win:
                return True
            time.sleep(0.02)
        return self.active_window() == win

    def _keycode(self, keysym_name):
        if self.XT is None:
            return 0
        keysym = self.X.XStringToKeysym(keysym_name.encode('ascii'))
        return self.X.XKeysymToKeycode(self.display, ctypes.c_ulong(keysym))

    def switch_tab(self):
        """给当前聚焦的窗口发 Ctrl+Tab，切到下一个标签页。"""
        if self.XT is None:
            return False
        ctrl = self._keycode('Control_L')
        tab = self._keycode('Tab')
        if not ctrl or not tab:
            return False
        self.XT.XTestFakeKeyEvent(self.display, ctrl, 1, 0)
        self.XT.XTestFakeKeyEvent(self.display, tab, 1, 0)
        self.XT.XTestFakeKeyEvent(self.display, tab, 0, 0)
        self.XT.XTestFakeKeyEvent(self.display, ctrl, 0, 0)
        self.X.XFlush(self.display)
        return True


def title_matches(title, task, marker):
    """窗口标题是否就是本次会话对应的 DSH 对话。

    浏览器里可能有多个 DSH 标签页，甚至同一个窗口里还有别的网页：只认同时带
    DSH 标记（默认 `— DeepSeek Harness`）和会话标题（卡片第一行）的标题，
    这样“回到对应对话”才不会被别的标签页误触发。
    """
    if not title:
        return False
    if marker:
        if marker not in title:
            return False
    elif title != 'DeepSeek Harness':
        return False
    return not task or task in title


def is_target_conversation(x11, payload, win):
    """前台窗口是否是本次会话对应的对话（而不是浏览器里的别的标签页）。"""
    if not x11 or not x11.display or not win:
        return False
    return title_matches(x11.title(win), payload.get('task') or '', payload.get('titleMarker') or '')


def focus_conversation(x11, payload, trace_path):
    """把本次会话对应的 DSH 对话切到前台。

    先看有没有窗口已经显示目标对话；否则激活发起会话的浏览器窗口，用 Ctrl+Tab
    逐个标签页找标题匹配的那一个（Chrome / Firefox 都支持）。找不到就停在浏览器窗口。
    """
    if not x11 or not x11.display:
        return False
    task = payload.get('task') or ''
    marker = payload.get('titleMarker') or ''
    client = normalize(payload.get('clientExe') or '')

    for win in x11.clients():
        if title_matches(x11.title(win), task, marker):
            if x11.activate(win):
                trace(trace_path, 'click: activate conversation hwnd=%s title=%s' % (hex(win), x11.title(win)))
                return True

    candidates = []
    if client:
        candidates = [win for win in x11.clients() if normalize(x11.process_name(win)) == client]
    if not candidates:
        candidates = [win for win in x11.clients() if marker and marker in x11.title(win)]
    if not candidates:
        candidates = [
            win for win in x11.clients()
            if normalize(x11.process_name(win)) in LINUX_BROWSER_PROCESSES
        ]
    trace(trace_path, 'click: focus client=%s candidates=%d' % (client, len(candidates)))
    if not candidates:
        trace(trace_path, 'click: conversation window not found')
        return False

    for win in candidates[:4]:
        if not x11.activate(win):
            continue
        deadline = time.monotonic() + 0.6
        while time.monotonic() < deadline and x11.active_window() != win:
            time.sleep(0.02)
        if title_matches(x11.title(win), task, marker):
            trace(trace_path, 'click: activate conversation hwnd=%s title=%s' % (hex(win), x11.title(win)))
            return True
        seen = {x11.title(win)}
        for _ in range(30):
            if not x11.switch_tab():
                break
            time.sleep(0.12)
            title = x11.title(win)
            if title_matches(title, task, marker):
                trace(trace_path, 'click: switch to conversation hwnd=%s title=%s' % (hex(win), title))
                return True
            if title in seen:
                break
            seen.add(title)
    trace(trace_path, 'click: conversation tab not found')
    return False



# --- 配色与动画参数 ---------------------------------------------------------
# 卡片背景/文字在“较黑”和“较白”两套主题之间按余弦曲线往复渐变：
#   k = 0.5 - 0.5 * cos(2πt / PULSE_PERIOD)   →  0(黑) ↔ 1(白) ↔ 0(黑)
PULSE_MS = 50
PULSE_PERIOD = 4.0  # 秒
ENTER_MS = 320      # 入场动画时长
ENTER_OFFSET_X = 42
ENTER_OFFSET_Y = 30

DARK_BG = (44, 44, 46)        # #2C2C2E
LIGHT_BG = (230, 230, 234)    # #E6E6EA
DARK_FG = (249, 250, 251)     # #F9FAFB
LIGHT_FG = (28, 28, 31)       # #1C1C1F
DARK_SUB = (173, 178, 184)    # #ADB2B8
LIGHT_SUB = (58, 58, 64)      # #3A3A40
DARK_HINT = (173, 178, 184, 0.56)
LIGHT_HINT = (28, 28, 31, 0.55)
DARK_BORDER = (255, 255, 255, 0.14)
LIGHT_BORDER = (0, 0, 0, 0.12)
DARK_GLOW = (255, 255, 255, 0.08)
LIGHT_GLOW = (0, 0, 0, 0.18)
DARK_CLOSE = (173, 178, 184, 0.75)
LIGHT_CLOSE = (28, 28, 31, 0.75)

# 归属信息缺失时的浏览器兜底：DSH 网页一般跑在这些进程里。
LINUX_BROWSER_PROCESSES = (
    'chrome', 'chromium', 'chromium-browser', 'google-chrome',
    'firefox', 'brave-browser', 'msedge',
)


def mix_channel(a, b, k):
    return round(a + (b - a) * k)


def mix_rgb(a, b, k):
    return '#%02X%02X%02X' % (
        mix_channel(a[0], b[0], k),
        mix_channel(a[1], b[1], k),
        mix_channel(a[2], b[2], k),
    )


def mix_rgba(a, b, k):
    return 'rgba(%d,%d,%d,%.3f)' % (
        mix_channel(a[0], b[0], k),
        mix_channel(a[1], b[1], k),
        mix_channel(a[2], b[2], k),
        a[3] + (b[3] - a[3]) * k,
    )


def card_css(k):
    """按插值系数 k∈[0,1] 生成卡片样式；k 由余弦曲线驱动，形成黑↔白呼吸渐变。"""
    glow = mix_rgba(DARK_GLOW, LIGHT_GLOW, k)
    return f"""
    window {{ background-color: transparent; }}
    .card {{
      background-color: {mix_rgb(DARK_BG, LIGHT_BG, k)};
      border: 1px solid {mix_rgba(DARK_BORDER, LIGHT_BORDER, k)};
      border-radius: 14px;
      padding: 14px 18px;
      box-shadow: 0 0 {mix_channel(14, 26, k)}px {glow};
    }}
    .task {{ color: {mix_rgb(DARK_FG, LIGHT_FG, k)}; font-size: 16px; font-weight: 600; }}
    .kind {{ color: {mix_rgb(DARK_SUB, LIGHT_SUB, k)}; font-size: 13px; }}
    .hint {{ color: {mix_rgba(DARK_HINT, LIGHT_HINT, k)}; font-size: 12px; }}
    button.close {{
      color: {mix_rgba(DARK_CLOSE, LIGHT_CLOSE, k)};
      background: transparent; border: none; box-shadow: none;
      padding: 0 6px; min-height: 0; min-width: 0; font-size: 16px;
    }}
    button.close:hover {{ color: {mix_rgb(DARK_FG, LIGHT_FG, k)}; }}
    """.encode('utf-8')



def tone_wav(tone):
    """合成一小段 WAV：ding = 高音「钉～」铃声；dong = 四声下滑的「咚」。"""
    import shutil
    import struct
    import tempfile
    import wave

    rate = 44100
    if tone == 'dong':
        duration = 0.62

        def frequency(t):
            # 四声：从约 520Hz 快速下滑到约 220Hz
            return 520.0 - 300.0 * min(1.0, t / 0.45)

        def envelope(t):
            return min(1.0, t / 0.012) * math.exp(-t / 0.30)
    else:
        duration = 0.72

        def frequency(t):
            return 1760.0  # A6，清脆的「钉」

        def envelope(t):
            return min(1.0, t / 0.004) * math.exp(-t / 0.18)

    frames = bytearray()
    phase = 0.0
    total = int(rate * duration)
    for index in range(total):
        t = index / rate
        phase += 2.0 * math.pi * frequency(t) / rate
        if tone == 'dong':
            sample = 0.82 * math.sin(phase) + 0.18 * math.sin(2.0 * phase)
        else:
            sample = 0.72 * math.sin(phase) + 0.22 * math.sin(2.0 * phase) + 0.12 * math.sin(3.0 * phase)
        value = max(-1.0, min(1.0, sample * envelope(t) * 0.35))
        frames += struct.pack('<h', int(value * 32767))

    handle, path = tempfile.mkstemp(prefix='dsh-popup-', suffix='.wav')
    os.close(handle)
    with wave.open(path, 'wb') as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(rate)
        output.writeframes(bytes(frames))
    return path


def play_sound(tone, trace_path=''):
    """播放提示音；依次尝试 paplay / pw-play / aplay / ffplay，播完删除临时 WAV。"""
    import shutil
    import threading

    try:
        path = tone_wav('dong' if tone == 'dong' else 'ding')
    except Exception as error:
        trace(trace_path, 'sound: generate failed %s' % error)
        return
    players = (
        ('paplay', [path]),
        ('pw-play', [path]),
        ('aplay', ['-q', path]),
        ('ffplay', ['-nodisp', '-autoexit', '-loglevel', 'quiet', path]),
    )
    for name, args in players:
        executable = shutil.which(name)
        if not executable:
            continue
        try:
            process = subprocess.Popen([executable] + args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception:
            continue

        def cleanup(proc=process, wav=path):
            try:
                proc.wait(timeout=5)
            except Exception:
                pass
            try:
                os.remove(wav)
            except Exception:
                pass

        threading.Thread(target=cleanup, daemon=True).start()
        return
    try:
        os.remove(path)
    except Exception:
        pass


def run_gtk(payload, x11, Gtk, Gdk, GLib, task, kind, hint, trace_path):
    window = Gtk.Window()
    window.set_decorated(False)
    window.set_resizable(False)
    window.set_keep_above(True)
    window.set_skip_taskbar_hint(True)
    window.set_skip_pager_hint(True)
    window.set_accept_focus(False)
    window.set_focus_on_map(False)
    window.set_type_hint(Gdk.WindowTypeHint.NOTIFICATION)
    window.set_opacity(0.0)

    screen = window.get_screen()
    visual = screen.get_rgba_visual()
    if visual is not None and screen.is_composited():
        window.set_visual(visual)
        window.set_app_paintable(True)

    provider = Gtk.CssProvider()
    provider.load_from_data(card_css(0.0))
    Gtk.StyleContext.add_provider_for_screen(screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

    card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=7)
    card.get_style_context().add_class('card')
    card.set_size_request(300, -1)
    card.set_margin_start(12)
    card.set_margin_end(12)
    card.set_margin_top(12)
    card.set_margin_bottom(12)

    header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    task_label = Gtk.Label(label=task)
    task_label.set_xalign(0.0)
    task_label.set_ellipsize(3)  # Pango.EllipsizeMode.END
    task_label.set_max_width_chars(28)
    task_label.get_style_context().add_class('task')
    header.pack_start(task_label, True, True, 0)

    kind_label = Gtk.Label(label=kind)
    kind_label.set_xalign(0.0)
    kind_label.set_ellipsize(3)
    kind_label.set_max_width_chars(28)
    kind_label.get_style_context().add_class('kind')

    hint_label = Gtk.Label(label=hint)
    hint_label.set_xalign(0.0)
    hint_label.set_ellipsize(3)
    hint_label.set_max_width_chars(28)
    hint_label.get_style_context().add_class('hint')

    state = {'poll': None, 'closed': False, 'pulse': None, 'phase0': time.monotonic()}

    def close_card(reason=''):
        if state['closed']:
            return
        state['closed'] = True
        for key in ('poll', 'pulse'):
            source = state.get(key)
            if source:
                try:
                    GLib.source_remove(source)
                except Exception:
                    pass
                state[key] = None
        if reason:
            trace(trace_path, 'close: ' + reason)
        trace(trace_path, 'card: closed')
        Gtk.main_quit()

    close_button = Gtk.Button(label='×')
    close_button.get_style_context().add_class('close')
    close_button.set_relief(Gtk.ReliefStyle.NONE)
    close_button.set_tooltip_text('关闭')
    close_button.connect('clicked', lambda *_: close_card('close button'))
    header.pack_end(close_button, False, False, 0)

    card.pack_start(header, False, False, 0)
    card.pack_start(kind_label, False, False, 0)
    card.pack_start(hint_label, False, False, 0)
    if not hint:
        hint_label.hide()

    window.add(card)

    def activate_target():
        if not payload.get('activateDSHOnClick', True) or not x11.display:
            return
        focus_conversation(x11, payload, trace_path)

    def on_click(_widget, event):
        if event.button != 1:
            return False
        activate_target()
        close_card('card click')
        return True

    window.connect('button-press-event', on_click)

    def poll():
        active = x11.active_window()
        if is_target_conversation(x11, payload, active):
            trace(trace_path, 'auto-close: conversation title=%s' % x11.title(active))
            close_card()
            return False
        return True

    duration = int(payload.get('durationMs') or 0)
    if duration > 0:
        GLib.timeout_add(duration, lambda: (close_card('duration'), False)[1])

    window.show_all()
    if payload.get('sound'):
        play_sound(payload.get('soundTone') or 'ding', trace_path)

    def place():
        width = window.get_allocated_width()
        height = window.get_allocated_height()
        area = screen.get_monitor_workarea(screen.get_primary_monitor())
        gap = 24
        pad = 12
        x = area.x + area.width - gap - width + pad
        y = area.y + area.height - gap - height + pad
        trace(trace_path, 'card: geometry x=%d y=%d w=%d h=%d' % (x, y, width, height))
        animate_in(x, y)
        return False

    def animate_in(x, y):
        """入场特效：从右下方滑入 + 淡入（ease-out cubic）。"""
        started = time.monotonic()

        def frame():
            if state['closed']:
                return False
            t = min(1.0, (time.monotonic() - started) * 1000.0 / ENTER_MS)
            ease = 1.0 - (1.0 - t) ** 3
            window.set_opacity(ease)
            window.move(
                x + round(ENTER_OFFSET_X * (1.0 - ease)),
                y + round(ENTER_OFFSET_Y * (1.0 - ease)),
            )
            if t >= 1.0:
                window.set_opacity(1.0)
                window.move(x, y)
                return False
            return True

        window.set_opacity(0.0)
        window.move(x + ENTER_OFFSET_X, y + ENTER_OFFSET_Y)
        GLib.timeout_add(16, frame)

    def pulse():
        """颜色呼吸：余弦曲线在较黑 ↔ 较白之间往复渐变。"""
        if state['closed']:
            return False
        elapsed = time.monotonic() - state['phase0']
        k = 0.5 - 0.5 * math.cos(2.0 * math.pi * elapsed / PULSE_PERIOD)
        try:
            provider.load_from_data(card_css(k))
        except Exception:
            pass
        return True

    GLib.idle_add(place)
    state['pulse'] = GLib.timeout_add(PULSE_MS, pulse)

    if payload.get('autoCloseOnDSHFocus', True) and x11.display:
        poll_ms = int(payload.get('pollMs') or 400)
        state['poll'] = GLib.timeout_add(poll_ms, poll)

    trace(trace_path, 'card: showing')
    Gtk.main()
    return 0


def main():
    payload = read_payload()
    if not payload:
        return 1
    task = payload.get('task') or 'DSH 任务'
    kind = payload.get('kind') or ''
    hint = payload.get('hintText') or ''
    trace_path = payload.get('traceFile') or ''

    x11 = X11()
    if payload.get('skipWhenDSHFocused', True) and x11.display:
        active = x11.active_window()
        if is_target_conversation(x11, payload, active):
            trace(trace_path, 'skip: conversation foreground title=%s' % x11.title(active))
            return 0

    try:
        import gi
        gi.require_version('Gtk', '3.0')
        gi.require_version('Gdk', '3.0')
        from gi.repository import Gdk, GLib, Gtk
    except Exception as error:
        trace(trace_path, 'gtk unavailable: %s' % error)
        try:
            body = kind + (('\n' + hint) if hint else '')
            subprocess.run(
                ['notify-send', '-a', 'DeepSeek Harness', '-u', 'normal', task, body],
                check=False,
            )
        except Exception:
            pass
        return 0

    return run_gtk(payload, x11, Gtk, Gdk, GLib, task, kind, hint, trace_path)


if __name__ == '__main__':
    sys.exit(main())
