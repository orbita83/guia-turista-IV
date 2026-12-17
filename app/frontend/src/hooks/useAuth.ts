import { useCallback, useEffect, useMemo, useRef, useState } from 'react';

import {
  ApiContractError,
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

const MIN_REFRESH_DELAY_MS = 250;
const REFRESH_RETRY_BASE_MS = 2_000;
const REFRESH_RETRY_MAX_MS = 30_000;
const MAX_REFRESH_RETRIES = 4;

interface RefreshSchedule {
  delayMs: number;
  deadlineMs: number | null;
  attempt: number;
  cycle: number;
}

export function computeRefreshDelayMs(expiresInSeconds: number): number {
  if (!Number.isFinite(expiresInSeconds) || expiresInSeconds <= 0) return 0;
  const totalMs = expiresInSeconds * 1000;
  const leadMs = Math.min(60_000, Math.floor(totalMs * 0.2));
  return Math.max(MIN_REFRESH_DELAY_MS, totalMs - leadMs);
}

export function computeRefreshRetryDelayMs(
  attempt: number,
  remainingMs: number | null,
): number | null {
  if (!Number.isInteger(attempt) || attempt < 0 || attempt >= MAX_REFRESH_RETRIES) {
    return null;
  }
  const backoffMs = Math.min(REFRESH_RETRY_MAX_MS, REFRESH_RETRY_BASE_MS * 2 ** attempt);
  if (remainingMs === null) return backoffMs;
  if (!Number.isFinite(remainingMs) || remainingMs <= MIN_REFRESH_DELAY_MS) return null;
  return Math.min(backoffMs, Math.max(MIN_REFRESH_DELAY_MS, remainingMs - MIN_REFRESH_DELAY_MS));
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
  const [refreshSchedule, setRefreshSchedule] = useState<RefreshSchedule | null>(null);
  const [needsOnlineRecovery, setNeedsOnlineRecovery] = useState(false);
  const refreshCycleRef = useRef(0);
  const previousUserIdRef = useRef<string | null>(null);
  const pendingAuthExpiresInRef = useRef<number | null>(null);

  const scheduleRefresh = useCallback((expiresInSeconds: number) => {
    if (!Number.isFinite(expiresInSeconds) || expiresInSeconds <= 0) return;
    const delayMs = computeRefreshDelayMs(expiresInSeconds);
    if (delayMs <= 0) return;
    refreshCycleRef.current += 1;
    setNeedsOnlineRecovery(false);
    setRefreshSchedule({
      delayMs,
      deadlineMs: Date.now() + expiresInSeconds * 1000,
      attempt: 0,
      cycle: refreshCycleRef.current,
    });
  }, []);

  const scheduleImmediateRefresh = useCallback((deadlineMs: number | null = null) => {
    refreshCycleRef.current += 1;
    setNeedsOnlineRecovery(false);
    setRefreshSchedule({
      delayMs: 0,
      deadlineMs,
      attempt: 0,
      cycle: refreshCycleRef.current,
    });
  }, []);

  const scheduleRetry = useCallback(
    (nextAttempt: number, delayMs: number, deadlineMs: number | null) => {
      refreshCycleRef.current += 1;
      setRefreshSchedule({
        delayMs,
        deadlineMs,
        attempt: nextAttempt,
        cycle: refreshCycleRef.current,
      });
    },
    [],
  );

  useEffect(() => {
    const currentId = usuario?.id ?? null;
    const previousId = previousUserIdRef.current;
    previousUserIdRef.current = currentId;

    if (!currentId) {
      pendingAuthExpiresInRef.current = null;
      if (previousId !== null) {
        setRefreshSchedule(null);
        setNeedsOnlineRecovery(false);
        setSavedGoogleUser(readSavedGoogleUser());
      }
      return;
    }

    if (currentId !== previousId) {
      const pendingExpiresIn = pendingAuthExpiresInRef.current;
      pendingAuthExpiresInRef.current = null;
      if (pendingExpiresIn !== null) {
        scheduleRefresh(pendingExpiresIn);
        return;
      }
      if (
        typeof tokenExpiresInSeconds === 'number' &&
        Number.isFinite(tokenExpiresInSeconds) &&
        tokenExpiresInSeconds > 0
      ) {
        scheduleRefresh(tokenExpiresInSeconds);
        return;
      }
      if (usuario?.tipo === 'local') {
        scheduleImmediateRefresh(null);
      }
    }
  }, [
    scheduleImmediateRefresh,
    scheduleRefresh,
    tokenExpiresInSeconds,
    usuario?.id,
    usuario?.tipo,
  ]);

  useEffect(() => {
    if (!usuario?.id || !refreshSchedule) return;
    if (!Number.isFinite(refreshSchedule.delayMs) || refreshSchedule.delayMs < 0) return;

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
          if (error instanceof ApiError && error.status === 401) {
            setRefreshSchedule(null);
            setNeedsOnlineRecovery(false);
            onSessionExpired();
            return;
          }
          if (error instanceof ApiContractError) {
            setRefreshSchedule(null);
            setNeedsOnlineRecovery(false);
            return;
          }
          const remainingMs =
            refreshSchedule.deadlineMs === null ? null : refreshSchedule.deadlineMs - Date.now();
          const retryDelayMs = computeRefreshRetryDelayMs(refreshSchedule.attempt, remainingMs);
          if (retryDelayMs !== null) {
            setNeedsOnlineRecovery(true);
            scheduleRetry(refreshSchedule.attempt + 1, retryDelayMs, refreshSchedule.deadlineMs);
            return;
          }
          setRefreshSchedule(null);
          setNeedsOnlineRecovery(true);
          addToast(
            'Não foi possível renovar a sessão automaticamente. Verifique sua conexão.',
            'erro',
          );
        });
    }, refreshSchedule.delayMs);

    return () => {
      cancelled = true;
      controller.abort();
      window.clearTimeout(timerId);
    };
  }, [addToast, onSessionExpired, refreshSchedule, scheduleRefresh, scheduleRetry, usuario?.id]);

  useEffect(() => {
    if (!usuario?.id || !needsOnlineRecovery) return;
    const handleOnline = () => {
      scheduleImmediateRefresh(refreshSchedule?.deadlineMs ?? null);
    };
    window.addEventListener('online', handleOnline);
    return () => window.removeEventListener('online', handleOnline);
  }, [needsOnlineRecovery, refreshSchedule?.deadlineMs, scheduleImmediateRefresh, usuario?.id]);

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

  const finalizePasswordSession = useCallback(
    async (expiresInSeconds: number) => {
      clearSavedGoogleUser();
      setSavedGoogleUser(null);
      let loaded = false;
      pendingAuthExpiresInRef.current = expiresInSeconds;
      try {
        loaded = await finalizeSession();
        if (loaded) {
          scheduleRefresh(expiresInSeconds);
        }
      } finally {
        if (!loaded) {
          pendingAuthExpiresInRef.current = null;
        }
      }
    },
    [finalizeSession, scheduleRefresh],
  );

  const loginWithPassword = useCallback(
    async (payload: LoginLocalPayload) => {
      const tokenMeta = await entrarComSenha(payload);
      await finalizePasswordSession(tokenMeta.expiresInSeconds);
    },
    [finalizePasswordSession],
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
      await finalizePasswordSession(tokenMeta.expiresInSeconds);
    },
    [finalizePasswordSession],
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
    pendingAuthExpiresInRef.current = null;
    setRefreshSchedule(null);
    setNeedsOnlineRecovery(false);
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
