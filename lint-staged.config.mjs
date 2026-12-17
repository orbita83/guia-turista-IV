// Configuração do lint-staged, executado pelo .husky/pre-commit.
export default {
  // vp check executa Oxfmt + Oxlint type-aware + typecheck no workspace frontend (~1 s).
  'app/frontend/**/*.{js,cjs,mjs,jsx,ts,tsx,css,json}': () =>
    'npm run check --workspace @guia/frontend',
  // Executa Ruff apenas nos arquivos Python staged do backend (uv -> .venv -> python).
  'app/backend/**/*.py': (files) =>
    `node scripts/run-backend-python.mjs -m ruff check ${files
      .map((file) => JSON.stringify(file.replaceAll('\\', '/')))
      .join(' ')}`,
  // Recusa o lock gerado por um npm de outra versão major que a do packageManager.
  'package-lock.json': 'node scripts/check-package-manager.mjs',
};
