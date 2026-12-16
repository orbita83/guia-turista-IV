// Bloqueia o commit de package-lock.json gerado por um npm de outra versão major que a do packageManager.
// npm 10 e npm 11 geram lockfiles diferentes, e o `npm ci` no CI rejeita um lock incompatível.
import { spawnSync } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';

const projectRoot = resolve(import.meta.dirname, '..');
const { packageManager } = JSON.parse(readFileSync(resolve(projectRoot, 'package.json'), 'utf8'));
const expected = /^npm@(\d+)\.\d+\.\d+$/.exec(packageManager ?? '');

if (!expected) {
  console.error(
    `O campo "packageManager" do package.json deve ter o formato npm@<versão>, mas é "${packageManager}".`,
  );
  process.exit(1);
}

// Quando executado via npx/npm, o user agent informa o npm em uso; fora dele, consulta o npm do PATH.
function currentNpmVersion() {
  const fromUserAgent = /^npm\/(\d+\.\d+\.\d+)/.exec(process.env.npm_config_user_agent ?? '');
  if (fromUserAgent) return fromUserAgent[1];
  const result = spawnSync('npm', ['-v'], {
    encoding: 'utf8',
    shell: process.platform === 'win32',
  });
  return result.status === 0 ? result.stdout.trim() : '';
}

const current = currentNpmVersion();

if (!/^\d+\./.test(current)) {
  console.error('Não foi possível obter a versão do npm.');
  process.exit(1);
}

if (current.split('.')[0] !== expected[1]) {
  console.error(
    [
      `O package-lock.json só pode ser commitado com o npm ${expected[1]}.x (packageManager: ${packageManager}), mas o npm atual é ${current}.`,
      'Um lock gerado por outra versão major do npm pode falhar no `npm ci` do CI.',
      'Para corrigir (use o Node.js definido em .node-version):',
      '  nvm use',
      '  npm install --package-lock-only',
      '  git add package-lock.json',
    ].join('\n'),
  );
  process.exit(1);
}
