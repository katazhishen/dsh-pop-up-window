import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import { existsSync, readFileSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import test from 'node:test'

import {
  DEFAULT_CONFIG,
  LINUX_DSH_PROCESSES,
  apply,
  buildLinuxPayload,
  buildLinuxProbeScript,
  buildLinuxScript,
  isClientProcess,
  isDshProcess,
  spawnLinuxDialog,
} from '../lib/index.mjs'

test('Linux DSH process names are recognised and .exe is normalised away', () => {
  for (const name of ['dsh', 'dsh-desktop', 'DeepSeek Harness', 'DeepSeek Harness.exe']) {
    assert.equal(isDshProcess(name), true, name)
  }
  assert.equal(isDshProcess('chrome'), false)
  assert.equal(isClientProcess('chrome', ['Chrome']), true)
  assert.equal(isClientProcess('chrome.exe', ['chrome']), true)
  assert.equal(isClientProcess('dsh', []), true)
  assert.equal(isClientProcess('Obsidian.exe', ['obsidian']), true)
  assert.ok(LINUX_DSH_PROCESSES.includes('dsh'))
})

test('Linux card renderer is GTK3 + X11, with notify-send fallback', () => {
  const script = buildLinuxScript()
  for (const needle of [
    "gi.require_version('Gtk', '3.0')",
    'Gtk.Window()',
    'set_keep_above(True)',
    'set_skip_taskbar_hint(True)',
    'Gtk.CssProvider()',
    'card_css',
    'math.cos',
    'PULSE_PERIOD',
    'ENTER_MS',
    'set_size_request(300',
    'title_matches',
    'focus_conversation',
    'switch_tab',
    'XTestFakeKeyEvent',
    'tone_wav',
    'paplay',
    'button.close',
    '_NET_ACTIVE_WINDOW',
    '_NET_WM_PID',
    '_NET_WM_STATE_HIDDEN',
  ]) {
    assert.ok(script.includes(needle), `linux-card.py missing ${needle}`)
  }
  assert.ok(script.includes('notify-send'), 'fallback missing')
  assert.ok(!script.includes('powershell'), 'no PowerShell on Linux')
})

test('Linux probe script reads the foreground process name', () => {
  const probe = buildLinuxProbeScript()
  for (const needle of ['_NET_ACTIVE_WINDOW', '_NET_WM_PID', '/proc/%d/comm', 'XGetWindowProperty']) {
    assert.ok(probe.includes(needle), `probe missing ${needle}`)
  }
})

test('Linux payload carries the card facts and clamps timing', () => {
  const payload = buildLinuxPayload('修复 CI', '权限确认', {
    ...DEFAULT_CONFIG,
    foregroundPollMs: 5,
    durationMs: 0,
    clientExe: 'chrome',
  })
  assert.equal(payload.task, '修复 CI')
  assert.equal(payload.kind, '权限确认')
  assert.equal(payload.pollMs, 100)
  assert.equal(payload.durationMs, 0)
  assert.equal(payload.clientExe, 'chrome')
  assert.equal(payload.titleMarker, DEFAULT_CONFIG.dshWindowTitleMarker)
  assert.deepEqual(payload.dshProcesses, LINUX_DSH_PROCESSES)
  assert.equal(payload.skipWhenDSHFocused, true)
  assert.equal(payload.autoCloseOnDSHFocus, true)
  assert.equal(payload.activateDSHOnClick, true)
  assert.equal(payload.sound, true)
  assert.equal(payload.soundTone, 'ding')

  const complete = buildLinuxPayload('t', '任务完成', DEFAULT_CONFIG)
  assert.equal(complete.soundTone, 'dong')

  const slow = buildLinuxPayload('t', 'k', { ...DEFAULT_CONFIG, foregroundPollMs: 99999, durationMs: 8000 })
  assert.equal(slow.pollMs, 2000)
  assert.equal(slow.durationMs, 8000)
})

test('linux-card.py parses as Python', { skip: spawnSync('python3', ['-V']).status !== 0 ? 'python3 missing' : false }, () => {
  const result = spawnSync('python3', [
    '-c',
    'import ast,sys; ast.parse(open(sys.argv[1], encoding="utf-8").read())',
    new URL('../lib/linux-card.py', import.meta.url).pathname,
  ])
  assert.equal(result.status, 0, String(result.stderr))
})

test('spawnLinuxDialog shows and closes a card', {
  skip: process.platform !== 'linux' ? 'Linux-only' : (!process.env.DISPLAY ? 'no DISPLAY' : false),
}, async () => {
  const traceFile = join(tmpdir(), `dsh-popup-linux-test-${process.pid}.log`)
  rmSync(traceFile, { force: true })
  const child = spawnLinuxDialog('Linux 自检', '插件自检', {
    ...DEFAULT_CONFIG,
    skipWhenDSHFocused: false,
    autoCloseOnDSHFocus: false,
    durationMs: 300,
    traceFile,
  })
  const code = await new Promise((resolve) => child.once('exit', resolve))
  assert.equal(code, 0)
  const trace = readFileSync(traceFile, 'utf8')
  assert.match(trace, /card: showing/)
  assert.match(trace, /close: duration/)
  assert.match(trace, /card: closed/)
  rmSync(traceFile, { force: true })
  assert.ok(existsSync(new URL('../lib/linux-card.py', import.meta.url)))
})

test('Linux: with no clientProcesses, the foreground app is remembered as the client', () => {
  const original = process.platform
  Object.defineProperty(process, 'platform', { value: 'linux', configurable: true })
  try {
    const handlers = {}
    const shown = []
    const ctx = {
      on(event, handler) { handlers[event] = handler },
      effect(fn) { fn() },
      logger: { warn() {} },
      get() { return undefined },
    }
    apply(ctx, { ...DEFAULT_CONFIG }, {
      spawnDialog: (task, kind, config) => {
        shown.push({ task, kind, config })
        return { pid: 1, once() {} }
      },
      foregroundProcessName: (callback) => callback('chrome'),
    })
    const agent = { id: 'a1', session: { id: 's1', header: {} } }
    handlers['agent/status']({ agent, status: 'running' })
    handlers['approval/request']({ agent, toolName: 'pwsh', callId: 'c1' }, () => {})
    assert.equal(shown.length, 1)
    assert.equal(shown[0].config.clientExe, 'chrome')
  } finally {
    Object.defineProperty(process, 'platform', { value: original, configurable: true })
  }
})

test('Linux: a foreground DSH process is never recorded as a client', () => {
  const original = process.platform
  Object.defineProperty(process, 'platform', { value: 'linux', configurable: true })
  try {
    const handlers = {}
    const shown = []
    const ctx = {
      on(event, handler) { handlers[event] = handler },
      effect(fn) { fn() },
      logger: { warn() {} },
      get() { return undefined },
    }
    apply(ctx, { ...DEFAULT_CONFIG }, {
      spawnDialog: (task, kind, config) => {
        shown.push({ task, kind, config })
        return { pid: 1, once() {} }
      },
      foregroundProcessName: (callback) => callback('dsh'),
    })
    const agent = { id: 'a1', session: { id: 's1', header: {} } }
    handlers['agent/status']({ agent, status: 'running' })
    handlers['approval/request']({ agent, toolName: 'pwsh', callId: 'c1' }, () => {})
    assert.equal(shown.length, 1)
    assert.equal(shown[0].config.clientExe, '')
  } finally {
    Object.defineProperty(process, 'platform', { value: original, configurable: true })
  }
})

test('linux-card.py breathes between dark and light themes', {
  skip: spawnSync('python3', ['-V']).status !== 0 ? 'python3 missing' : false,
}, () => {
  const code = [
    'import importlib.util, math, sys',
    "spec = importlib.util.spec_from_file_location('linux_card', sys.argv[1])",
    'mod = importlib.util.module_from_spec(spec)',
    'spec.loader.exec_module(mod)',
    'dark = mod.card_css(0.0).decode()',
    'light = mod.card_css(1.0).decode()',
    "assert '#2C2C2E' in dark, dark",
    "assert '#E6E6EA' in light, light",
    "assert '#F9FAFB' in dark and '#1C1C1F' in light",
    "assert mod.PULSE_PERIOD > 0 and mod.ENTER_MS > 0",
    "assert mod.mix_channel(0, 100, 0.5) == 50",
    "print('ok')",
  ].join('\n')
  const result = spawnSync('python3', [
    '-c', code, new URL('../lib/linux-card.py', import.meta.url).pathname,
  ])
  assert.equal(result.status, 0, String(result.stderr))
})

test('linux-card.py matches the specific conversation, not just any browser tab', {
  skip: spawnSync('python3', ['-V']).status !== 0 ? 'python3 missing' : false,
}, () => {
  const code = [
    'import importlib.util, sys',
    "spec = importlib.util.spec_from_file_location('linux_card', sys.argv[1])",
    'mod = importlib.util.module_from_spec(spec)',
    'spec.loader.exec_module(mod)',
    "m = mod.title_matches",
    "assert m('测试新下载的插件 — DeepSeek Harness - Google Chrome', '测试新下载的插件', '— DeepSeek Harness')",
    "assert not m('Rainbow Tab - Google Chrome', '测试新下载的插件', '— DeepSeek Harness')",
    "assert not m('别的会话 — DeepSeek Harness - Google Chrome', '测试新下载的插件', '— DeepSeek Harness')",
    "assert m('DeepSeek Harness', '', '')",
    "assert m('会话 — DeepSeek Harness', '', '— DeepSeek Harness')",
    "assert not m('', '任务', '— DeepSeek Harness')",
    "print('ok')",
  ].join('\n')
  const result = spawnSync('python3', [
    '-c', code, new URL('../lib/linux-card.py', import.meta.url).pathname,
  ])
  assert.equal(result.status, 0, String(result.stderr))
})
