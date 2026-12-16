import { execFileSync } from 'node:child_process';
import { readFileSync, realpathSync } from 'node:fs';
import { resolve } from 'node:path';
import { pathToFileURL } from 'node:url';
import { parseArgs } from 'node:util';
import conventions from './conventions.cjs';
import { isValidWorkBranchName } from './validate-branch.mjs';

const { prefixes } = conventions;

export const conventionalTitlePattern = new RegExp(
  `^(?:${prefixes.join('|')})\\([^()\\s][^()]*\\): \\p{Ll}.+$`,
  'u',
);
export const releaseTitlePattern = /^release: publicar versão \d+\.\d+\.\d+$/;
export const hotfixBranchPattern = /^fix\/[a-z][a-z0-9]*(?:-[a-z0-9]+)*$/;

const REQUIRED_SECTIONS = ['Descrição', 'Alterações realizadas', 'Validação'];
const NON_EMPTY_SECTIONS = ['Descrição', 'Alterações realizadas'];

function parseBodySections(body) {
  const cleanBody = String(body ?? '').replace(/<!--[\s\S]*?-->/g, '');
  const headingRegex = /^##\s+(.+)$/gm;
  const matches = [...cleanBody.matchAll(headingRegex)];
  const sections = new Map();

  for (let i = 0; i < matches.length; i += 1) {
    const match = matches[i];
    const title = match[1].trim();
    const contentStart = match.index + match[0].length;
    const contentEnd = i + 1 < matches.length ? matches[i + 1].index : cleanBody.length;
    sections.set(title, cleanBody.slice(contentStart, contentEnd));
  }

  return sections;
}

function hasMeaningfulContent(sectionContent) {
  const stripped = sectionContent.replace(/^\s*[-*]\s*$/gm, '').trim();
  return stripped.length > 0;
}

/** Valida título, branch de origem e corpo de um Pull Request contra as convenções do projeto. */
export function validatePullRequest({ title, headRef, baseRef, body }) {
  const errors = [];
  const trimmedTitle = String(title ?? '').trim();
  const normalizedHead = String(headRef ?? '').trim();
  const normalizedBase = String(baseRef ?? '').trim();

  if (normalizedBase === 'main') {
    const validMainTitle =
      releaseTitlePattern.test(trimmedTitle) || conventionalTitlePattern.test(trimmedTitle);
    if (!validMainTitle) {
      errors.push(
        `Título de PR inválido para "${normalizedBase}": "${trimmedTitle}". Use "release: publicar versão X.Y.Z" ou "prefixo(escopo): descricao curta" (hotfix).`,
      );
    }

    const validMainBranch =
      normalizedHead === 'development' || hotfixBranchPattern.test(normalizedHead);
    if (!validMainBranch) {
      errors.push(
        `Branch de origem inválida para "${normalizedBase}": "${normalizedHead}". Apenas "development" ou "fix/descricao-curta" podem abrir PR para main.`,
      );
    }
  } else {
    if (!conventionalTitlePattern.test(trimmedTitle)) {
      errors.push(
        `Título de PR inválido: "${trimmedTitle}". Use "prefixo(escopo): descricao curta" com prefixo ${prefixes.join(', ')}, escopo obrigatório e descrição iniciando com letra minúscula.`,
      );
    }

    if (!isValidWorkBranchName(normalizedHead)) {
      errors.push(
        `Branch de origem inválida: "${normalizedHead}". Use "prefixo/descricao-curta" em minúsculas com hífens (prefixos: ${prefixes.join(', ')}).`,
      );
    }
  }

  const sections = parseBodySections(body);
  for (const sectionName of REQUIRED_SECTIONS) {
    if (!sections.has(sectionName)) {
      errors.push(`O corpo do PR deve conter a seção obrigatória "## ${sectionName}".`);
      continue;
    }

    if (
      NON_EMPTY_SECTIONS.includes(sectionName) &&
      !hasMeaningfulContent(sections.get(sectionName))
    ) {
      errors.push(`A seção "## ${sectionName}" do PR não pode ficar vazia.`);
    }
  }

  return { valid: errors.length === 0, errors };
}

function currentGitBranch() {
  try {
    return execFileSync('git', ['rev-parse', '--abbrev-ref', 'HEAD'], {
      encoding: 'utf8',
    }).trim();
  } catch {
    return '';
  }
}

function runCli() {
  let values;
  try {
    ({ values } = parseArgs({
      args: process.argv.slice(2),
      options: {
        title: { type: 'string' },
        head: { type: 'string' },
        base: { type: 'string' },
        body: { type: 'string' },
        'body-file': { type: 'string' },
        help: { type: 'boolean', short: 'h' },
      },
      strict: true,
    }));
  } catch (error) {
    console.error(`Argumento inválido: ${error.message}`);
    process.exitCode = 1;
    return;
  }

  if (values.help) {
    console.log(
      [
        'Uso: node scripts/validate-pr.mjs [opções]',
        '  --title <texto>        Título do PR (ou PR_TITLE)',
        '  --head <branch>        Branch de origem (ou PR_HEAD_REF; padrão: branch atual)',
        '  --base <branch>        Branch de destino (ou PR_BASE_REF; padrão: development)',
        '  --body <texto>         Corpo do PR em Markdown (ou PR_BODY)',
        '  --body-file <caminho>  Arquivo com o corpo do PR em Markdown',
      ].join('\n'),
    );
    return;
  }

  const title = values.title ?? process.env.PR_TITLE ?? '';
  const headRef = values.head ?? process.env.PR_HEAD_REF ?? currentGitBranch();
  const baseRef = values.base ?? process.env.PR_BASE_REF ?? 'development';
  let body = values.body ?? process.env.PR_BODY ?? '';

  if (values['body-file']) {
    try {
      body = readFileSync(resolve(process.cwd(), values['body-file']), 'utf8');
    } catch (error) {
      console.error(
        `Não foi possível ler o arquivo de corpo "${values['body-file']}": ${error.message}`,
      );
      process.exitCode = 1;
      return;
    }
  }

  const result = validatePullRequest({
    title,
    headRef,
    baseRef,
    body,
  });

  if (!result.valid) {
    console.error('Pull Request fora dos padrões do repositório:');
    for (const error of result.errors) {
      console.error(`- ${error}`);
    }
    process.exitCode = 1;
    return;
  }

  console.log('Padrões de Pull Request validados com sucesso.');
}

const isEntrypoint =
  Boolean(process.argv[1]) &&
  import.meta.url === pathToFileURL(realpathSync(process.argv[1])).href;

if (isEntrypoint) {
  runCli();
}
