import { spawnSync } from 'node:child_process'
import { existsSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import path from 'node:path'

const frontendRoot = path.dirname(fileURLToPath(import.meta.url))
const repositoryRoot = path.resolve(frontendRoot, '..', '..')
const backendRoot = path.join(repositoryRoot, 'backend')
const windowsPython = path.join(backendRoot, '.venv', 'Scripts', 'python.exe')
const unixPython = path.join(backendRoot, '.venv', 'bin', 'python')
const python = process.env.COMPANYOS_BACKEND_PYTHON ??
  (existsSync(windowsPython) ? windowsPython : existsSync(unixPython) ? unixPython : 'python')

const result = spawnSync(
  python,
  [path.join(backendRoot, 'e2e', 'run_e2e.py')],
  { cwd: backendRoot, env: process.env, stdio: 'inherit' },
)

if (result.error) {
  console.error(`Could not start the E2E Python runner: ${result.error.message}`)
  process.exit(1)
}
process.exit(result.status ?? 1)
