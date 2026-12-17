import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import test from 'node:test';
import { isValidBranchName, isValidWorkBranchName } from './validate-branch.mjs';
import { validatePullRequest } from './validate-pr.mjs';

const projectRoot = resolve(import.meta.dirname, '..');

const VALID_PR_BODY = `## Descrição

Configura os hooks locais e o fluxo de validação no CI.

## Alterações realizadas

- Adiciona Husky, Commitlint e lint-staged

## Validação

- [x] \`npm run check\` executado sem erros
`;

function runNodeScript(scriptRelativePath, input = undefined) {
  return spawnSync(process.execPath, [resolve(projectRoot, scriptRelativePath)], {
    cwd: projectRoot,
    encoding: 'utf8',
    input,
  });
}

function runCommitlint(message) {
  return spawnSync('npx', ['--no-install', 'commitlint'], {
    cwd: projectRoot,
    encoding: 'utf8',
    input: `${message}\n`,
    shell: process.platform === 'win32',
  });
}

test('validate-branch: aceita branches permanentes e padrões de trabalho válidos', () => {
  assert.equal(isValidBranchName('main'), true);
  assert.equal(isValidBranchName('development'), true);
  assert.equal(isValidWorkBranchName('main'), false);
  assert.equal(isValidWorkBranchName('development'), false);

  for (const branch of [
    'feat/nova-rota',
    'fix/ajuste-1',
    'docs/guia-husky',
    'refactor/api-clientes',
    'test/cobertura-sse',
    'chore/ci-pipeline',
  ]) {
    assert.equal(isValidBranchName(branch), true, `esperava aceitar ${branch}`);
    assert.equal(isValidWorkBranchName(branch), true, `esperava aceitar trabalho ${branch}`);
  }
});

test('validate-branch: rejeita nomes fora do padrão', () => {
  for (const branch of [
    'feature/foo',
    'feat/Maiuscula',
    'feat/com_underline',
    'integracao/frontend-backend',
    'feat/',
    'feat/com-acentuação',
    'feat/-inicio',
  ]) {
    assert.equal(isValidBranchName(branch), false, `esperava rejeitar ${branch}`);
  }
});

test('validate-branch CLI: valida refs recebidas via stdin', () => {
  const validPush = runNodeScript(
    'scripts/validate-branch.mjs',
    'abc123 abc123 refs/heads/feat/nova-rota refs/heads/feat/nova-rota\n',
  );
  assert.equal(validPush.status, 0, validPush.stderr);

  const permanentPush = runNodeScript(
    'scripts/validate-branch.mjs',
    'abc123 abc123 refs/heads/development refs/heads/development\n',
  );
  assert.equal(permanentPush.status, 0, permanentPush.stderr);

  const deletePush = runNodeScript(
    'scripts/validate-branch.mjs',
    '(delete) 0000000000000000000000000000000000000000 refs/heads/qualquer-nome refs/heads/qualquer-nome\n',
  );
  assert.equal(deletePush.status, 0, deletePush.stderr);

  const invalidPush = runNodeScript(
    'scripts/validate-branch.mjs',
    'abc123 abc123 refs/heads/feature/invalida refs/heads/feature/invalida\n',
  );
  assert.equal(invalidPush.status, 1);
  assert.match(invalidPush.stderr, /Nome de branch remota inválido/);
});

test('validate-pr: aceita PR de desenvolvimento, release e hotfix válidos', () => {
  const devPr = validatePullRequest({
    title: 'feat(backend): adiciona endpoint de altimetria',
    headRef: 'feat/endpoint-altimetria',
    baseRef: 'development',
    body: VALID_PR_BODY,
  });
  assert.equal(devPr.valid, true, devPr.errors.join('\n'));

  const releasePr = validatePullRequest({
    title: 'release: publicar versão 0.2.0',
    headRef: 'development',
    baseRef: 'main',
    body: VALID_PR_BODY,
  });
  assert.equal(releasePr.valid, true, releasePr.errors.join('\n'));

  const hotfixPr = validatePullRequest({
    title: 'fix(api): corrige timeout no streaming',
    headRef: 'fix/corrige-timeout',
    baseRef: 'main',
    body: VALID_PR_BODY,
  });
  assert.equal(hotfixPr.valid, true, hotfixPr.errors.join('\n'));
});

test('validate-pr: rejeita título, branch ou corpo fora do padrão', () => {
  const missingScope = validatePullRequest({
    title: 'feat: adiciona endpoint sem escopo',
    headRef: 'feat/endpoint',
    baseRef: 'development',
    body: VALID_PR_BODY,
  });
  assert.equal(missingScope.valid, false);

  const uppercaseSubject = validatePullRequest({
    title: 'feat(hooks): Comeca com maiuscula',
    headRef: 'feat/hooks',
    baseRef: 'development',
    body: VALID_PR_BODY,
  });
  assert.equal(uppercaseSubject.valid, false);

  const invalidPrefix = validatePullRequest({
    title: 'style(ui): ajusta cores',
    headRef: 'feat/cores',
    baseRef: 'development',
    body: VALID_PR_BODY,
  });
  assert.equal(invalidPrefix.valid, false);

  const invalidHeadBranch = validatePullRequest({
    title: 'feat(hooks): configura husky',
    headRef: 'feature/errada',
    baseRef: 'development',
    body: VALID_PR_BODY,
  });
  assert.equal(invalidHeadBranch.valid, false);

  const invalidMainSource = validatePullRequest({
    title: 'feat(hooks): configura husky',
    headRef: 'feat/hooks',
    baseRef: 'main',
    body: VALID_PR_BODY,
  });
  assert.equal(invalidMainSource.valid, false);

  const missingSections = validatePullRequest({
    title: 'feat(hooks): configura husky',
    headRef: 'feat/hooks',
    baseRef: 'development',
    body: '## Descrição\n\nTexto apenas na descrição.',
  });
  assert.equal(missingSections.valid, false);
  assert.equal(missingSections.errors.length, 2);

  const commentOnlyBody = validatePullRequest({
    title: 'feat(hooks): configura husky',
    headRef: 'feat/hooks',
    baseRef: 'development',
    body: `## Descrição
<!-- Comentário de instrução -->

## Alterações realizadas
<!-- Lista -->
-

## Validação
- [ ] item`,
  });
  assert.equal(commentOnlyBody.valid, false);
  assert.equal(commentOnlyBody.errors.length, 2);
});

test('commitlint: aceita mensagem válida e rejeita mensagens fora da convenção', () => {
  const valid = runCommitlint('feat(hooks): configura husky e commitlint');
  assert.equal(valid.status, 0, valid.stderr + valid.stdout);

  for (const invalidMessage of [
    'fix: sem escopo',
    'feat(hooks): Comeca com maiuscula',
    'invalid(hooks): prefixo invalido',
  ]) {
    const result = runCommitlint(invalidMessage);
    assert.notEqual(
      result.status,
      0,
      `esperava commitlint rejeitar "${invalidMessage}"`,
    );
  }
});

test('validate-pr CLI: aceita flags --title, --head, --base e --body-file', (t) => {
  const tempDir = mkdtempSync(join(tmpdir(), 'guia-pr-test-'));
  t.after(() => rmSync(tempDir, { recursive: true, force: true }));

  const bodyFile = join(tempDir, 'pr-body.md');
  writeFileSync(bodyFile, VALID_PR_BODY, 'utf8');

  const valid = spawnSync(
    process.execPath,
    [
      resolve(projectRoot, 'scripts/validate-pr.mjs'),
      '--title',
      'feat(hooks): configura validacao local de pr',
      '--head',
      'feat/validacao-pr',
      '--base',
      'development',
      '--body-file',
      bodyFile,
    ],
    { cwd: projectRoot, encoding: 'utf8' },
  );
  assert.equal(valid.status, 0, valid.stderr);
  assert.match(valid.stdout, /validados com sucesso/);

  const invalid = spawnSync(
    process.execPath,
    [
      resolve(projectRoot, 'scripts/validate-pr.mjs'),
      '--title',
      'feat: titulo sem escopo',
      '--head',
      'feature/invalida',
      '--base',
      'development',
      '--body-file',
      bodyFile,
    ],
    { cwd: projectRoot, encoding: 'utf8' },
  );
  assert.equal(invalid.status, 1);
  assert.match(invalid.stderr, /Pull Request fora dos padrões/);
});

test('check-package-manager: aprova execução com o npm major configurado', () => {
  const result = runNodeScript('scripts/check-package-manager.mjs');
  assert.equal(result.status, 0, result.stderr);
});
