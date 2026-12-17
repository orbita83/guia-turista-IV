import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vite-plus/test';

import { PostRegisterLoginError } from '../hooks/useAuth';
import { ApiError } from '../services/api';
import { LocalAuthForm } from './LocalAuthForm';

describe('LocalAuthForm', () => {
  it('permite entrar com e-mail e senha usando apenas o teclado', async () => {
    const user = userEvent.setup();
    const onLogin = vi.fn(async () => undefined);
    render(<LocalAuthForm isBusy={false} onLogin={onLogin} onRegister={vi.fn()} />);

    await user.tab();
    expect(screen.getByRole('tab', { name: 'Entrar' })).toHaveFocus();

    await user.tab();
    expect(screen.getByLabelText('E-mail')).toHaveFocus();
    await user.keyboard('ana@example.com');

    await user.tab();
    expect(screen.getByLabelText('Senha')).toHaveFocus();
    await user.keyboard('segredo123{Enter}');

    expect(onLogin).toHaveBeenCalledWith({
      email: 'ana@example.com',
      senha: 'segredo123',
    });
  });

  it('alterna entre abas pelo teclado e conclui cadastro válido', async () => {
    const user = userEvent.setup();
    const onRegister = vi.fn(async () => undefined);
    render(<LocalAuthForm isBusy={false} onLogin={vi.fn()} onRegister={onRegister} />);

    const loginTab = screen.getByRole('tab', { name: 'Entrar' });
    loginTab.focus();
    await user.keyboard('{ArrowRight}');

    const registerTab = screen.getByRole('tab', { name: 'Criar conta' });
    expect(registerTab).toHaveAttribute('aria-selected', 'true');
    expect(registerTab).toHaveFocus();

    await user.type(screen.getByLabelText('Nome'), 'Ana Silva');
    await user.type(screen.getByLabelText('E-mail'), 'ana@example.com');
    await user.type(screen.getByLabelText('Senha'), 'segredo123');
    await user.click(screen.getByRole('button', { name: 'Criar conta' }));

    expect(onRegister).toHaveBeenCalledWith({
      nome: 'Ana Silva',
      email: 'ana@example.com',
      senha: 'segredo123',
    });
  });

  it('valida campos localmente e move foco para o primeiro campo inválido', async () => {
    const user = userEvent.setup();
    const onRegister = vi.fn(async () => undefined);
    render(<LocalAuthForm isBusy={false} onLogin={vi.fn()} onRegister={onRegister} />);

    await user.click(screen.getByRole('tab', { name: 'Criar conta' }));
    await user.type(screen.getByLabelText('Nome'), 'Ana');
    await user.type(screen.getByLabelText('E-mail'), 'ana@example.com');
    await user.type(screen.getByLabelText('Senha'), 'curta');
    await user.click(screen.getByRole('button', { name: 'Criar conta' }));

    expect(onRegister).not.toHaveBeenCalled();
    expect(screen.getByText('A senha deve ter entre 8 e 128 caracteres.')).toBeInTheDocument();
    expect(screen.getByLabelText('Senha')).toHaveAttribute('aria-invalid', 'true');
    expect(screen.getByLabelText('Senha')).toHaveFocus();
  });

  it('exibe alerta e foca e-mail em erro 401 no login', async () => {
    const user = userEvent.setup();
    const onLogin = vi.fn(async () => {
      throw new ApiError('E-mail ou senha inválidos.', 401);
    });
    render(<LocalAuthForm isBusy={false} onLogin={onLogin} onRegister={vi.fn()} />);

    await user.type(screen.getByLabelText('E-mail'), 'ana@example.com');
    await user.type(screen.getByLabelText('Senha'), 'errada123');
    await user.click(screen.getByRole('button', { name: 'Entrar com e-mail' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('E-mail ou senha inválidos.');
    expect(screen.getByLabelText('E-mail')).toHaveFocus();
  });

  it('exibe erro 409 de e-mail duplicado no cadastro e foca o campo de e-mail', async () => {
    const user = userEvent.setup();
    const onRegister = vi.fn(async () => {
      throw new ApiError('E-mail já cadastrado.', 409);
    });
    render(<LocalAuthForm isBusy={false} onLogin={vi.fn()} onRegister={onRegister} />);

    await user.click(screen.getByRole('tab', { name: 'Criar conta' }));
    await user.type(screen.getByLabelText('Nome'), 'Ana');
    await user.type(screen.getByLabelText('E-mail'), 'ana@example.com');
    await user.type(screen.getByLabelText('Senha'), 'segredo123');
    await user.click(screen.getByRole('button', { name: 'Criar conta' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('E-mail já cadastrado.');
    const emailInput = screen.getByLabelText('E-mail');
    expect(emailInput).toHaveAttribute('aria-invalid', 'true');
    expect(emailInput).toHaveFocus();
  });

  it('associa erros 422 da API aos campos do formulário', async () => {
    const user = userEvent.setup();
    const onRegister = vi.fn(async () => {
      throw new ApiError('O servidor respondeu com HTTP 422.', 422, {
        email: 'Domínio não permitido',
        senha: 'Senha recusada',
      });
    });
    render(<LocalAuthForm isBusy={false} onLogin={vi.fn()} onRegister={onRegister} />);

    await user.click(screen.getByRole('tab', { name: 'Criar conta' }));
    await user.type(screen.getByLabelText('Nome'), 'Ana');
    await user.type(screen.getByLabelText('E-mail'), 'ana@example.com');
    await user.type(screen.getByLabelText('Senha'), 'segredo123');
    await user.click(screen.getByRole('button', { name: 'Criar conta' }));

    expect(await screen.findByText('Domínio não permitido')).toBeInTheDocument();
    expect(screen.getByText('Senha recusada')).toBeInTheDocument();
    expect(screen.getByLabelText('E-mail')).toHaveFocus();
  });

  it('alterna para login com aviso se login automático pós-cadastro falhar', async () => {
    const user = userEvent.setup();
    const onRegister = vi.fn(async () => {
      throw new PostRegisterLoginError(
        'Conta criada com sucesso! Entre com seu e-mail e senha para continuar.',
      );
    });
    render(<LocalAuthForm isBusy={false} onLogin={vi.fn()} onRegister={onRegister} />);

    await user.click(screen.getByRole('tab', { name: 'Criar conta' }));
    await user.type(screen.getByLabelText('Nome'), 'Ana');
    await user.type(screen.getByLabelText('E-mail'), 'ana@example.com');
    await user.type(screen.getByLabelText('Senha'), 'segredo123');
    await user.click(screen.getByRole('button', { name: 'Criar conta' }));

    expect(await screen.findByRole('status')).toHaveTextContent('Conta criada com sucesso!');
    expect(screen.getByRole('tab', { name: 'Entrar' })).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByLabelText('E-mail')).toHaveValue('ana@example.com');
    expect(screen.getByLabelText('Senha')).toHaveValue('');
    expect(screen.getByLabelText('Senha')).toHaveFocus();
  });
});
