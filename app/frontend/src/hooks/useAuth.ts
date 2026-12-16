import { useCallback, useEffect, useMemo, useRef, useState } from 'react';

import {
  ApiError,
  autenticarComGoogle,
  cadastrarUsuario,
  encerrarSessao,
  entrarComoVisitante,
  entrarComSenha,
  renovarSessao,
  restaurarGoogle,
} from '../services/api';
import {
  clearSavedGoogleUser,
  readSavedGoogleUser,
  saveGoogleUser,
} from '../services/savedGoogleUser';
import type {
  CadastroLocalPayload,
  LoginLocalPayload,
  ToastMessage,
  Usuario,
} from '../types/domain';
import { useSessionTimer } from './useSessionTimer';

export class PostRegisterLoginError extends Error {
  constructor(
    message = 'Conta criada com sucesso! Entre com seu e-mail e senha para continuar.',
    options?: ErrorOptions,
  ) {
    super(message, options);
    this.name = 'PostRegisterLoginError';
  }
}

export function computeRefreshDelayMs(expiresInSeconds: number): number {
  if (!Number.isFinite(expiresInSeconds) || expiresInSeconds <= 0) return 0;
  const totalMs = expiresInSeconds * 1000;
  const leadMs = Math.min(60_000, Math.floor(totalMs * 0.2));
  return Math.max(250, totalMs - leadMs);
}

interface UseAuthOptions {
  usuario: Usuario | null;
  visitorRemainingMs?: number | null;
  tokenExpiresInSeconds?: number | null;
  runSessionAction: (action: () => Promise<unknown>) => Promise<boolean>;
  finalizeSession: () => Promise<boolean>;
  onSessionExpired: () => void;
  addToast: (message: string, type?: ToastMessage['tipo']) => void;
}

export function useAuth({
  usuario,
  visitorRemainingMs,
  tokenExpiresInSeconds,
  runSessionAction,
  finalizeSession,
  onSessionExpired,
  addToast,
}: UseAuthOptions) {
  const [savedGoogleUser, setSavedGoogleUser] = useState(readSavedGoogleUser);
  const [refreshSchedule, setRefreshSchedule] = useState<{
    expiresInSeconds: number;
    cycle: number;
  } | null>(null);
  const refreshCycleRef = useRef(0);
  const previousUserIdRef = useRef<string | null>(usuario?.id ?? null);

  const scheduleRefresh = useCallback((expiresInSeconds: number) => {
    if (!Number.isFinite(expiresInSeconds) || expiresInSeconds <= 0) return;
    refreshCycleRef.current += 1;
    setRefreshSchedule({ expiresInSeconds, cycle: refreshCycleRef.current });
  }, []);

  useEffect(() => {
    const currentId = usuario?.id ?? null;
    const previousId = previousUserIdRef.current;
    previousUserIdRef.current = currentId;

    if (!currentId) {
      if (previousId !== null) {
        setRefreshSchedule(null);
        setSavedGoogleUser(readSavedGoogleUser());
      }
      return;
    }

    if (
      currentId !== previousId &&
      typeof tokenExpiresInSeconds === 'number' &&
      Number.isFinite(tokenExpiresInSeconds) &&
      tokenExpiresInSeconds > 0
    ) {
      scheduleRefresh(tokenExpiresInSeconds);
    }
  }, [scheduleRefresh, tokenExpiresInSeconds, usuario?.id]);

  useEffect(() => {
    if (!usuario?.id || !refreshSchedule) return;
    const delayMs = computeRefreshDelayMs(refreshSchedule.expiresInSeconds);
    if (delayMs <= 0) return;

    let cancelled = false;
    const controller = new AbortController();
    const timerId = window.setTimeout(() => {
      void renovarSessao(controller.signal)
        .then((refreshed) => {
          if (cancelled || controller.signal.aborted) return;
          scheduleRefresh(refreshed.expiresInSeconds);
        })
        .catch((error: unknown) => {
          if (cancelled || controller.signal.aborted) return;
          if (error instanceof DOMException && error.name === 'AbortError') return;
          setRefreshSchedule(null);
          if (error instanceof ApiError && error.status === 401) {
            onSessionExpired();
          }
        });
    }, delayMs);

    return () => {
      cancelled = true;
      controller.abort();
      window.clearTimeout(timerId);
    };
  }, [onSessionExpired, refreshSchedule, scheduleRefresh, usuario?.id]);

  const expiresAt = useMemo(
    () =>
      usuario?.tipo === 'visitante' &&
      typeof visitorRemainingMs === 'number' &&
      Number.isFinite(visitorRemainingMs) &&
      visitorRemainingMs >= 0
        ? Date.now() + visitorRemainingMs
        : null,
    [usuario?.id, usuario?.tipo, visitorRemainingMs],
  );
  const sessionTimer = useSessionTimer(expiresAt);

  const loginWithPassword = useCallback(
    async (payload: LoginLocalPayload) => {
      const tokenMeta = await entrarComSenha(payload);
      clearSavedGoogleUser();
      setSavedGoogleUser(null);
      const loaded = await finalizeSession();
      if (loaded) {
        scheduleRefresh(tokenMeta.expiresInSeconds);
      }
    },
    [finalizeSession, scheduleRefresh],
  );

  const registerWithPassword = useCallback(
    async (payload: CadastroLocalPayload) => {
      await cadastrarUsuario(payload);
      let tokenMeta;
      try {
        tokenMeta = await entrarComSenha({
          email: payload.email,
          senha: payload.senha,
        });
      } catch (error) {
        throw new PostRegisterLoginError(
          'Conta criada com sucesso! Entre com seu e-mail e senha para continuar.',
          { cause: error },
        );
      }
      clearSavedGoogleUser();
      setSavedGoogleUser(null);
      const loaded = await finalizeSession();
      if (loaded) {
        scheduleRefresh(tokenMeta.expiresInSeconds);
      }
    },
    [finalizeSession, scheduleRefresh],
  );

  const loginWithGoogle = useCallback(
    async (credential: string) => {
      await runSessionAction(async () => {
        await autenticarComGoogle(credential);
        clearSavedGoogleUser();
        setSavedGoogleUser(null);
      });
    },
    [runSessionAction],
  );

  const loginAsVisitor = useCallback(async () => {
    const previousGoogleUser = usuario?.tipo === 'google' ? usuario : null;
    await runSessionAction(async () => {
      await entrarComoVisitante();
      if (previousGoogleUser) {
        saveGoogleUser(previousGoogleUser);
        setSavedGoogleUser(previousGoogleUser);
      }
    });
  }, [runSessionAction, usuario]);

  const restoreGoogleUser = useCallback(async () => {
    if (!savedGoogleUser || usuario?.tipo !== 'visitante') return;
    const succeeded = await runSessionAction(() => restaurarGoogle());
    if (succeeded) {
      clearSavedGoogleUser();
      setSavedGoogleUser(null);
    } else {
      addToast('Saia do modo visitante e entre novamente com Google.');
    }
  }, [addToast, runSessionAction, savedGoogleUser, usuario?.tipo]);

  const logout = useCallback(async () => {
    setRefreshSchedule(null);
    await runSessionAction(async () => {
      await encerrarSessao();
      clearSavedGoogleUser();
      setSavedGoogleUser(null);
    });
  }, [runSessionAction]);

  return {
    savedGoogleUser,
    loginWithPassword,
    registerWithPassword,
    loginWithGoogle,
    loginAsVisitor,
    restoreGoogleUser,
    logout,
    sessionTimer,
  };
}
