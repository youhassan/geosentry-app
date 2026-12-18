import { spawn, spawnSync } from 'node:child_process'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const ROOT_DIR = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const isWin = process.platform === 'win32'

const children = []
let shuttingDown = false

function prefixStream(stream, tag, colorCode, target) {
  let buffer = ''
  stream.setEncoding('utf8')
  stream.on('data', (chunk) => {
    buffer += chunk
    const lines = buffer.split(/\r?\n/)
    buffer = lines.pop() ?? ''
    for (const line of lines) {
      target.write(`\x1b[${colorCode}m[${tag}]\x1b[0m ${line}\n`)
    }
  })
  stream.on('end', () => {
    if (buffer.length > 0) {
      target.write(`\x1b[${colorCode}m[${tag}]\x1b[0m ${buffer}\n`)
    }
  })
}

function killAll(exitCode = 0) {
  if (shuttingDown) return
  shuttingDown = true

  for (const child of children) {
    if (!child.pid) continue
    if (isWin) {
      spawnSync('taskkill', ['/pid', String(child.pid), '/T', '/F'], {
        stdio: 'ignore',
      })
    } else {
      try {
        process.kill(-child.pid, 'SIGTERM')
      } catch {
        child.kill('SIGTERM')
      }
    }
  }
  process.exit(exitCode)
}

function launch(tag, colorCode, command, args, cwd) {
  const child = spawn(command, args, {
    cwd,
    shell: isWin,
    detached: !isWin,
    stdio: ['ignore', 'pipe', 'pipe'],
    env: { ...process.env, FORCE_COLOR: '1' },
  })

  children.push(child)
  prefixStream(child.stdout, tag, colorCode, process.stdout)
  prefixStream(child.stderr, tag, colorCode, process.stderr)

  child.on('exit', (code) => {
    if (!shuttingDown && code !== 0 && code !== null) {
      console.error(`[${tag}] exited with code ${code}. Stopping all services...`)
      killAll(code)
    }
  })

  return child
}

process.on('SIGINT', () => killAll(0))
process.on('SIGTERM', () => killAll(0))

console.log('Starting GeoSentry Backend (port 8000) + Frontend (port 3000)...\n')

launch('backend ', '36', 'python', ['run.py'], resolve(ROOT_DIR, 'backend'))
launch('frontend', '32', 'npm', ['run', 'dev'], resolve(ROOT_DIR, 'frontend'))
