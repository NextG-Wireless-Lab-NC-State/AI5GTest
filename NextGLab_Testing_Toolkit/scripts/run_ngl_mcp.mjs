#!/usr/bin/env node
// Cross-platform launcher for the toolkit MCP server (stdio). Node is a required
// dependency on every platform, while `python` may be missing (only python3 / venv).
import { spawn, spawnSync } from 'node:child_process'
import { existsSync } from 'node:fs'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const win = process.platform === 'win32'

const candidates = [
  process.env.NGL_MCP_PYTHON,
  win ? join(root, '.venv', 'Scripts', 'python.exe') : join(root, '.venv', 'bin', 'python'),
  win ? 'python' : 'python3',
  win ? 'py' : 'python',
].filter(Boolean)

function usable(cmd) {
  if (cmd.includes('/') || cmd.includes('\\')) return existsSync(cmd)
  return spawnSync(cmd, ['--version'], { stdio: 'ignore' }).status === 0
}

const python = candidates.find(usable)
if (!python) {
  process.stderr.write(`nextglab MCP: no Python found (tried ${candidates.join(', ')})\n`)
  process.exit(127)
}

const sep = win ? ';' : ':'
const env = {
  ...process.env,
  NEXTGLAB_API_BASE:
    process.env.NEXTGLAB_API_BASE || process.env.NGL_API_BASE || 'http://127.0.0.1:8000',
  PYTHONPATH: [join(root, 'backend'), process.env.PYTHONPATH].filter(Boolean).join(sep),
}

const child = spawn(python, [join(root, 'scripts', 'ngl_testing_mcp.py')], {
  cwd: root,
  env,
  stdio: 'inherit',
})
child.on('exit', (code, signal) => process.exit(signal ? 1 : (code ?? 0)))
for (const sig of ['SIGINT', 'SIGTERM']) process.on(sig, () => child.kill(sig))
