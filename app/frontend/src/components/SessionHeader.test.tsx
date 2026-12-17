import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vite-plus/test';

import type { Usuario } from '../types/domain';
import { SessionHeader } from './SessionHeader';

function renderHeader(usuario: Usuario, savedGoogleUser: Usuario | null = null) {
  const onVisitorLogin = vi.fn();
  const onRestoreGoogle = vi.fn();
  const onLogout = vi.fn();
  render(
    <SessionHeader
      usuario={usuario}
      savedGoogleUser={savedGoogleUser}
      isBusy={false}
      onVisitorLogin={onVisitorLogin}
      onRestoreGoogle={onRestoreGoogle}
      onLogout={onLogout}
    />,
  );
  return { onVisitorLogin, onRestoreGoogle, onLogout };
}

describe('SessionHeader', () => {
  it('exibe rótulos e ações específicos para conta local', async () => {
    const user = userEvent.setup();
    const localUser: Usuario = {
      id: '10',
      nome: 'Ana Silva',
      email: 'ana@example.com',
      foto: '',
      tipo: 'local',
    };
    const { onVisitorLogin, onLogout } = renderHeader(localUser);

    await user.click(screen.getByRole('button', { name: 'Ana' }));
    expect(screen.getByText('🔑 Conta com E-mail')).toBeInTheDocument();
    expect(
      screen.getByRole('button', { name: /Alternar para Modo Visitante/ }),
    ).toBeInTheDocument();
    expect(screen.getByRole('button', { name: '🚪 Sair da Conta' })).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /Alternar para Modo Visitante/ }));
    expect(onVisitorLogin).toHaveBeenCalledOnce();

    await user.click(screen.getByRole('button', { name: 'Ana' }));
    await user.click(screen.getByRole('button', { name: '🚪 Sair da Conta' }));
    expect(onLogout).toHaveBeenCalledOnce();
  });

  it('mantém os rótulos de conta Google e visitante', async () => {
    const user = userEvent.setup();
    const googleUser: Usuario = {
      id: 'g-1',
      nome: 'Carlos Lima',
      email: 'carlos@gmail.com',
      foto: 'https://example.com/foto.jpg',
      tipo: 'google',
    };
    const { unmount } = render(
      <SessionHeader
        usuario={googleUser}
        savedGoogleUser={null}
        isBusy={false}
        onVisitorLogin={vi.fn()}
        onRestoreGoogle={vi.fn()}
        onLogout={vi.fn()}
      />,
    );

    await user.click(screen.getByRole('button', { name: 'Carlos' }));
    expect(screen.getByText('🔒 Conta Google Conectada')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: '🚪 Sair da Conta Google' })).toBeInTheDocument();
    unmount();

    const visitor: Usuario = {
      id: 'v-1',
      nome: 'Viajante Convidado',
      email: '',
      foto: '',
      tipo: 'visitante',
    };
    const { onRestoreGoogle } = renderHeader(visitor, googleUser);
    await user.click(screen.getByRole('button', { name: 'Viajante' }));
    expect(screen.getByText('👤 Modo Visitante')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: '🚪 Sair do Modo Visitante' })).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /Voltar para Carlos/ }));
    expect(onRestoreGoogle).toHaveBeenCalledOnce();
  });
});
