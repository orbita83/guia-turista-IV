import { realpathSync } from 'node:fs';
import { createInterface } from 'node:readline';
import { pathToFileURL } from 'node:url';
import conventions from './conventions.cjs';

const { prefixes, permanentBranches: permanentBranchList } = conventions;

export const permanentBranches = new Set(permanentBranchList);
export const branchPattern = new RegExp(
  `^(?:${prefixes.join('|')})/[a-z][a-z0-9]*(?:-[a-z0-9]+)*$`,
);

/** Verifica se o nome corresponde a uma branch de trabalho válida (`prefixo/descricao-curta`). */
export function isValidWorkBranchName(branch) {
  return (
    typeof branch === 'string' && !permanentBranches.has(branch) && branchPattern.test(branch)
  );
}

/** Verifica se o nome corresponde a uma branch permanente ou de trabalho válida. */
export function isValidBranchName(branch) {
  return (
    typeof branch === 'string' && (permanentBranches.has(branch) || branchPattern.test(branch))
  );
}

async function runCli() {
  let invalid = false;
  const refs = createInterface({ input: process.stdin, crlfDelay: Infinity });

  for await (const line of refs) {
    if (!line.trim()) continue;

    const fields = line.trim().split(/\s+/);
    if (fields.length !== 4) {
      console.error(`Referência de push inválida: ${line}`);
      invalid = true;
      continue;
    }

    const [localRef, localObject, remoteRef] = fields;
    if (!remoteRef.startsWith('refs/heads/')) continue;
    if (localRef === '(delete)' || /^0+$/.test(localObject)) continue;

    const branch = remoteRef.slice('refs/heads/'.length);
    if (isValidBranchName(branch)) continue;

    console.error(`Nome de branch remota inválido: ${branch} (${remoteRef})`);
    console.error(`Use prefixo/descricao-curta, com prefixo ${prefixes.join(', ')}.`);
    console.error('Use letras minúsculas, números e hífens na descrição, sem espaços ou acentos.');
    invalid = true;
  }

  if (invalid) process.exitCode = 1;
}

const isEntrypoint =
  Boolean(process.argv[1]) &&
  import.meta.url === pathToFileURL(realpathSync(process.argv[1])).href;

if (isEntrypoint) {
  await runCli();
}
