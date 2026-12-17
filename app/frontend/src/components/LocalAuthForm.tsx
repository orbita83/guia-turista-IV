import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
  type KeyboardEvent,
} from 'react';

import { PostRegisterLoginError } from '../hooks/useAuth';
import { ApiError } from '../services/api';
import type { CadastroLocalPayload, LoginLocalPayload } from '../types/domain';

type AuthMode = 'login' | 'register';
type AuthField = 'nome' | 'email' | 'senha';
type FieldErrors = Partial<Record<AuthField, string>>;

export interface LocalAuthFormProps {
  isBusy: boolean;
  onLogin: (payload: LoginLocalPayload) => Promise<void>;
  onRegister: (payload: CadastroLocalPayload) => Promise<void>;
}

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
const MIN_PASSWORD_LENGTH = 8;
const MAX_PASSWORD_LENGTH = 128;

function validateFields(mode: AuthMode, nome: string, email: string, senha: string): FieldErrors {
  const errors: FieldErrors = {};
  if (mode === 'register') {
    const trimmedName = nome.trim();
    if (!trimmedName) errors.nome = 'Informe seu nome.';
    else if (trimmedName.length > 120) errors.nome = 'O nome deve ter no máximo 120 caracteres.';
  }

  const trimmedEmail = email.trim();
  if (!trimmedEmail) errors.email = 'Informe seu e-mail.';
  else if (!EMAIL_PATTERN.test(trimmedEmail)) errors.email = 'Informe um e-mail válido.';

  if (mode === 'login') {
    if (!senha) errors.senha = 'Informe sua senha.';
  } else if (senha.length < MIN_PASSWORD_LENGTH || senha.length > MAX_PASSWORD_LENGTH) {
    errors.senha = 'A senha deve ter entre 8 e 128 caracteres.';
  }

  return errors;
}

function mapValidationFieldErrors(fieldErrors: Readonly<Record<string, string>>): FieldErrors {
  const mapped: FieldErrors = {};
  if (fieldErrors.nome) mapped.nome = fieldErrors.nome;
  const emailError = fieldErrors.email ?? fieldErrors.username;
  if (emailError) mapped.email = emailError;
  const passwordError = fieldErrors.senha ?? fieldErrors.password;
  if (passwordError) mapped.senha = passwordError;
  return mapped;
}

function safeServerDetail(message: string, fallback: string): string {
  return message && !message.startsWith('O servidor respondeu com HTTP') ? message : fallback;
}

export function LocalAuthForm({ isBusy, onLogin, onRegister }: LocalAuthFormProps) {
  const [mode, setMode] = useState<AuthMode>('login');
  const [nome, setNome] = useState('');
  const [email, setEmail] = useState('');
  const [senha, setSenha] = useState('');
  const [fieldErrors, setFieldErrors] = useState<FieldErrors>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [formNotice, setFormNotice] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  const submittingRef = useRef(false);
  const pendingFocusRef = useRef<{ mode: AuthMode; field: AuthField } | null>(null);
  const loginTabRef = useRef<HTMLButtonElement>(null);
  const registerTabRef = useRef<HTMLButtonElement>(null);
  const loginEmailRef = useRef<HTMLInputElement>(null);
  const loginPasswordRef = useRef<HTMLInputElement>(null);
  const registerNameRef = useRef<HTMLInputElement>(null);
  const registerEmailRef = useRef<HTMLInputElement>(null);
  const registerPasswordRef = useRef<HTMLInputElement>(null);

  const focusField = useCallback((targetMode: AuthMode, field: AuthField) => {
    if (targetMode === 'login') {
      if (field === 'senha') loginPasswordRef.current?.focus();
      else loginEmailRef.current?.focus();
      return;
    }
    if (field === 'nome') registerNameRef.current?.focus();
    else if (field === 'email') registerEmailRef.current?.focus();
    else registerPasswordRef.current?.focus();
  }, []);

  useEffect(() => {
    if (isSubmitting || isBusy || !pendingFocusRef.current) return;
    const target = pendingFocusRef.current;
    if (target.mode !== mode) return;
    pendingFocusRef.current = null;
    focusField(target.mode, target.field);
  }, [focusField, isBusy, isSubmitting, mode]);

  const firstErrorField = (targetMode: AuthMode, errors: FieldErrors): AuthField | undefined => {
    const order: AuthField[] =
      targetMode === 'register' ? ['nome', 'email', 'senha'] : ['email', 'senha'];
    return order.find((field) => Boolean(errors[field]));
  };

  const focusFirstError = (targetMode: AuthMode, errors: FieldErrors) => {
    const first = firstErrorField(targetMode, errors);
    if (first) focusField(targetMode, first);
  };

  const switchMode = (nextMode: AuthMode) => {
    if (nextMode === mode) return;
    setMode(nextMode);
    setFieldErrors({});
    setFormError(null);
    setFormNotice(null);
  };

  const handleTabKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    let nextMode: AuthMode | null = null;
    if (event.key === 'ArrowRight' || event.key === 'ArrowLeft') {
      nextMode = mode === 'login' ? 'register' : 'login';
    } else if (event.key === 'Home') {
      nextMode = 'login';
    } else if (event.key === 'End') {
      nextMode = 'register';
    }
    if (!nextMode) return;
    event.preventDefault();
    switchMode(nextMode);
    if (nextMode === 'login') loginTabRef.current?.focus();
    else registerTabRef.current?.focus();
  };

  const clearFieldError = (field: AuthField) => {
    if (!fieldErrors[field] && !formError) return;
    setFieldErrors((current) => ({ ...current, [field]: undefined }));
    setFormError(null);
  };

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (isBusy || isSubmitting || submittingRef.current) return;

    setFormError(null);
    setFormNotice(null);
    const localErrors = validateFields(mode, nome, email, senha);
    setFieldErrors(localErrors);
    if (Object.keys(localErrors).length > 0) {
      focusFirstError(mode, localErrors);
      return;
    }

    submittingRef.current = true;
    setIsSubmitting(true);
    try {
      if (mode === 'login') {
        await onLogin({ email: email.trim(), senha });
      } else {
        await onRegister({ nome: nome.trim(), email: email.trim(), senha });
      }
    } catch (error: unknown) {
      if (error instanceof PostRegisterLoginError) {
        pendingFocusRef.current = { mode: 'login', field: 'senha' };
        setMode('login');
        setSenha('');
        setFieldErrors({});
        setFormNotice(error.message);
        return;
      }
      if (error instanceof ApiError) {
        if (error.status === 401) {
          setFormError(safeServerDetail(error.message, 'E-mail ou senha inválidos.'));
          pendingFocusRef.current = { mode: 'login', field: 'email' };
          return;
        }
        if (error.status === 409) {
          const message = safeServerDetail(error.message, 'Este e-mail já está cadastrado.');
          setFieldErrors({ email: message });
          setFormError(message);
          pendingFocusRef.current = { mode: 'register', field: 'email' };
          return;
        }
        if (error.status === 422) {
          const mapped = mapValidationFieldErrors(error.fieldErrors);
          const first = firstErrorField(mode, mapped);
          if (first) {
            setFieldErrors(mapped);
            pendingFocusRef.current = { mode, field: first };
          } else {
            setFormError(
              safeServerDetail(error.message, 'Revise os dados informados e tente novamente.'),
            );
          }
          return;
        }
        setFormError(
          safeServerDetail(
            error.message,
            'Não foi possível concluir a autenticação. Tente novamente.',
          ),
        );
        return;
      }
      setFormError(
        error instanceof Error && error.message
          ? error.message
          : 'Não foi possível concluir a autenticação. Tente novamente.',
      );
    } finally {
      submittingRef.current = false;
      setIsSubmitting(false);
    }
  };

  const disabled = isBusy || isSubmitting;

  return (
    <div className="local-auth-block">
      <div
        className="auth-tabs"
        role="tablist"
        aria-label="Acesso com e-mail e senha"
        onKeyDown={handleTabKeyDown}
      >
        <button
          ref={loginTabRef}
          id="auth-tab-login"
          type="button"
          role="tab"
          aria-selected={mode === 'login'}
          aria-controls="local-auth-panel"
          tabIndex={mode === 'login' ? 0 : -1}
          className={`auth-tab${mode === 'login' ? ' is-active' : ''}`}
          onClick={() => switchMode('login')}
        >
          Entrar
        </button>
        <button
          ref={registerTabRef}
          id="auth-tab-register"
          type="button"
          role="tab"
          aria-selected={mode === 'register'}
          aria-controls="local-auth-panel"
          tabIndex={mode === 'register' ? 0 : -1}
          className={`auth-tab${mode === 'register' ? ' is-active' : ''}`}
          onClick={() => switchMode('register')}
        >
          Criar conta
        </button>
      </div>

      <div
        id="local-auth-panel"
        role="tabpanel"
        aria-labelledby={mode === 'login' ? 'auth-tab-login' : 'auth-tab-register'}
      >
        {formNotice && (
          <p className="auth-notice" role="status">
            {formNotice}
          </p>
        )}
        {formError && (
          <p className="auth-alert" role="alert">
            {formError}
          </p>
        )}

        <form className="auth-form" noValidate onSubmit={(event) => void handleSubmit(event)}>
          {mode === 'register' && (
            <div className="auth-field">
              <label className="form-label" htmlFor="auth-register-name">
                Nome
              </label>
              <input
                ref={registerNameRef}
                id="auth-register-name"
                name="nome"
                type="text"
                autoComplete="name"
                required
                maxLength={120}
                disabled={disabled}
                value={nome}
                aria-invalid={Boolean(fieldErrors.nome)}
                aria-describedby={fieldErrors.nome ? 'auth-register-name-error' : undefined}
                onChange={(event) => {
                  setNome(event.target.value);
                  clearFieldError('nome');
                }}
              />
              {fieldErrors.nome && (
                <p id="auth-register-name-error" className="field-error">
                  {fieldErrors.nome}
                </p>
              )}
            </div>
          )}

          <div className="auth-field">
            <label
              className="form-label"
              htmlFor={mode === 'login' ? 'auth-login-email' : 'auth-register-email'}
            >
              E-mail
            </label>
            <input
              ref={mode === 'login' ? loginEmailRef : registerEmailRef}
              id={mode === 'login' ? 'auth-login-email' : 'auth-register-email'}
              name="email"
              type="email"
              autoComplete="email"
              required
              maxLength={254}
              disabled={disabled}
              value={email}
              aria-invalid={Boolean(fieldErrors.email)}
              aria-describedby={
                fieldErrors.email
                  ? mode === 'login'
                    ? 'auth-login-email-error'
                    : 'auth-register-email-error'
                  : undefined
              }
              onChange={(event) => {
                setEmail(event.target.value);
                clearFieldError('email');
              }}
            />
            {fieldErrors.email && (
              <p
                id={mode === 'login' ? 'auth-login-email-error' : 'auth-register-email-error'}
                className="field-error"
              >
                {fieldErrors.email}
              </p>
            )}
          </div>

          <div className="auth-field">
            <label
              className="form-label"
              htmlFor={mode === 'login' ? 'auth-login-password' : 'auth-register-password'}
            >
              Senha
            </label>
            <input
              ref={mode === 'login' ? loginPasswordRef : registerPasswordRef}
              id={mode === 'login' ? 'auth-login-password' : 'auth-register-password'}
              name="senha"
              type="password"
              autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
              required
              minLength={mode === 'register' ? MIN_PASSWORD_LENGTH : undefined}
              maxLength={MAX_PASSWORD_LENGTH}
              disabled={disabled}
              value={senha}
              aria-invalid={Boolean(fieldErrors.senha)}
              aria-describedby={
                mode === 'register'
                  ? fieldErrors.senha
                    ? 'auth-register-password-hint auth-register-password-error'
                    : 'auth-register-password-hint'
                  : fieldErrors.senha
                    ? 'auth-login-password-error'
                    : undefined
              }
              onChange={(event) => {
                setSenha(event.target.value);
                clearFieldError('senha');
              }}
            />
            {mode === 'register' && (
              <p id="auth-register-password-hint" className="auth-hint">
                Use de 8 a 128 caracteres.
              </p>
            )}
            {fieldErrors.senha && (
              <p
                id={mode === 'login' ? 'auth-login-password-error' : 'auth-register-password-error'}
                className="field-error"
              >
                {fieldErrors.senha}
              </p>
            )}
          </div>

          <button type="submit" className="btn btn-primary auth-submit" disabled={disabled}>
            {mode === 'login'
              ? isSubmitting
                ? 'Entrando...'
                : 'Entrar com e-mail'
              : isSubmitting
                ? 'Criando conta...'
                : 'Criar conta'}
          </button>
        </form>
      </div>
    </div>
  );
}
