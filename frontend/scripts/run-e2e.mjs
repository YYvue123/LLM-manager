import { spawn } from 'node:child_process'
import { fileURLToPath } from 'node:url'
import path from 'node:path'
import http from 'node:http'
import { setTimeout as delay } from 'node:timers/promises'

const frontendDir = fileURLToPath(new URL('../', import.meta.url))
const backendDir = fileURLToPath(new URL('../../backend/', import.meta.url))
const backendPython = path.join(backendDir, '.venv', 'Scripts', 'python.exe')
const cmd = process.env.ComSpec || 'cmd.exe'

const processes = []

function start(command, args, cwd, options = {}) {
  const child = spawn(command, args, {
    cwd,
    stdio: 'inherit',
    windowsHide: true,
    env: options.env || process.env
  })
  processes.push(child)
  return child
}

async function waitFor(url, timeoutMs = 120_000) {
  const startedAt = Date.now()
  while (Date.now() - startedAt < timeoutMs) {
    const ok = await new Promise((resolve) => {
      const req = http.get(url, (res) => {
        res.resume()
        resolve(res.statusCode && res.statusCode < 500)
      })
      req.on('error', () => resolve(false))
      req.setTimeout(2_000, () => {
        req.destroy()
        resolve(false)
      })
    })
    if (ok) return
    await delay(1_000)
  }
  throw new Error(`Timed out waiting for ${url}`)
}

function killTree(child) {
  if (!child.pid || child.exitCode !== null) return Promise.resolve()

  if (process.platform === 'win32') {
    return new Promise((resolve) => {
      const killer = spawn('taskkill', ['/PID', String(child.pid), '/T', '/F'], {
        stdio: 'ignore',
        windowsHide: true
      })
      killer.on('exit', () => resolve())
      killer.on('error', () => resolve())
    })
  }

  try {
    child.kill('SIGTERM')
  } catch {}
  return Promise.resolve()
}

async function run() {
  console.log('[e2e] starting backend')
  start(
    backendPython,
    ['-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', '8000'],
    backendDir,
    { env: { ...process.env, LOG_LEVEL: 'WARNING' } }
  )
  console.log('[e2e] starting frontend')
  start(cmd, ['/d', '/s', '/c', 'npm.cmd', 'run', 'dev', '--', '--host', '127.0.0.1'], frontendDir)

  console.log('[e2e] waiting for backend')
  await waitFor('http://127.0.0.1:8000/docs')
  console.log('[e2e] waiting for frontend')
  await waitFor('http://127.0.0.1:5173')

  console.log('[e2e] running Playwright')
  const result = spawn(cmd, ['/d', '/s', '/c', 'npx.cmd', 'playwright', 'test'], {
    cwd: frontendDir,
    stdio: 'inherit',
    windowsHide: true
  })

  const code = await new Promise((resolve) => {
    result.on('close', resolve)
    result.on('error', () => resolve(1))
  })

  process.exitCode = code ?? 1
}

try {
  await run()
} catch (error) {
  console.error(error)
  process.exitCode = 1
} finally {
  await Promise.race([
    Promise.all(processes.map(killTree)),
    delay(5_000)
  ])
  process.exit(process.exitCode ?? 0)
}
