// Executa comandos Python no contexto de app/backend usando uv -> .venv -> python do PATH.
import { spawnSync } from 'node:child_process';
import { existsSync } from 'node:fs';
import { isAbsolute, relative, resolve } from 'node:path';

const projectRoot = resolve(import.meta.dirname, '..');
const backendDir = resolve(projectRoot, 'app', 'backend');
const args = process.argv.slice(2);

if (args.length === 0) {
  console.error('Uso: node scripts/run-backend-python.mjs <argumentos-python>');
  process.exit(1);
}

function isInsideDir(targetPath, dirPath) {
  const rel = relative(dirPath, targetPath);
  return rel !== '' && !rel.startsWith('..') && !isAbsolute(rel);
}

function normalizeBackendArg(arg) {
  if (arg.startsWith('-')) return arg;

  if (isAbsolute(arg)) {
    const absArg = resolve(arg);
    if (absArg === backendDir) return '.';
    if (isInsideDir(absArg, backendDir)) {
      return relative(backendDir, absArg).replaceAll('\\', '/');
    }
    return arg;
  }

  const absFromCwd = resolve(process.cwd(), arg);
  if (isInsideDir(absFromCwd, backendDir)) {
    return relative(backendDir, absFromCwd).replaceAll('\\', '/');
  }

  const absFromRoot = resolve(projectRoot, arg);
  if (existsSync(absFromRoot) && isInsideDir(absFromRoot, backendDir)) {
    return relative(backendDir, absFromRoot).replaceAll('\\', '/');
  }

  return arg;
}

const mappedArgs = args.map(normalizeBackendArg);

function requestedPythonModule(pythonArgs) {
  const moduleFlagIndex = pythonArgs.indexOf('-m');
  if (moduleFlagIndex === -1) return null;
  return pythonArgs[moduleFlagIndex + 1] ?? null;
}

function runCommand(command, commandArgs) {
  const result = spawnSync(command, commandArgs, {
    cwd: backendDir,
    stdio: 'inherit',
  });
  if (result.error) {
    console.error(`Falha ao executar "${command}": ${result.error.message}`);
    process.exit(1);
  }
  process.exit(result.status ?? 1);
}

function hasSystemPythonTool(command, moduleName) {
  if (moduleName) {
    const probe = spawnSync(
      command,
      [
        '-c',
        `import importlib.util, sys; sys.exit(0 if importlib.util.find_spec(${JSON.stringify(moduleName)}) else 1)`,
      ],
      { cwd: backendDir, stdio: 'ignore' },
    );
    return probe.status === 0;
  }
  const probe = spawnSync(command, ['--version'], {
    cwd: backendDir,
    stdio: 'ignore',
  });
  return probe.status === 0;
}

// 1. Tenta usar uv (alinhado aos scripts de app/backend/package.json).
const uvCheck = spawnSync('uv', ['--version'], { stdio: 'ignore' });
if (uvCheck.status === 0) {
  runCommand('uv', ['run', '--with-requirements', 'requirements.lock', 'python', ...mappedArgs]);
}

// 2. Fallback para o ambiente virtual local em app/backend/.venv.
const venvPython = resolve(
  backendDir,
  '.venv',
  process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python',
);
if (existsSync(venvPython)) {
  runCommand(venvPython, mappedArgs);
}

// 3. Fallback para python / python3 instalado no PATH com o módulo exigido.
const moduleName = requestedPythonModule(mappedArgs);
for (const pythonCmd of ['python', 'python3']) {
  if (hasSystemPythonTool(pythonCmd, moduleName)) {
    runCommand(pythonCmd, mappedArgs);
  }
}

const missingTarget = moduleName ? `com o módulo "${moduleName}"` : 'configurado';
console.error(
  [
    `Não foi possível executar o Python do backend ${missingTarget}.`,
    'Nenhum `uv` foi encontrado no PATH, `app/backend/.venv` não existe e nenhum Python global possui as dependências.',
    'Para configurar o ambiente do backend (veja docs/operacao/ambiente-e-configuracao.md):',
    '  - Instale o uv (https://docs.astral.sh/uv/), ou',
    '  - Crie o ambiente virtual local em app/backend:',
    '      cd app/backend',
    '      python -m venv .venv',
    '      # Windows: .venv\\Scripts\\Activate.ps1  |  Linux/macOS: source .venv/bin/activate',
    '      pip install -r requirements-dev.txt',
  ].join('\n'),
);
process.exit(1);
