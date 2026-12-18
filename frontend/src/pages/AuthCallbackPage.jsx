import { useEffect, useRef } from 'react';
import { useNavigate } from 'react-router-dom';
import Seo from '../components/Seo';
import { useAuth } from '../context/AuthContext';
import { exchangeOAuthLogin } from '../services/api';
import { emitToast } from '../utils/toast';

export default function AuthCallbackPage() {
  const { login } = useAuth();
  const navigate = useNavigate();
  // The exchange works once, and StrictMode runs effects twice.
  const started = useRef(false);

  useEffect(() => {
    if (started.current) return;
    started.current = true;

    exchangeOAuthLogin()
      .then(async (res) => {
        if (!res.ok) throw new Error('OAuth exchange failed');
        login((await res.json()).access_token);
        navigate('/', { replace: true });
      })
      .catch(() => {
        emitToast('Sign-in failed. Please try again.');
        navigate('/login', { replace: true });
      });
  }, [login, navigate]);

  return (
    <Seo
      title="Signing In"
      description="Completing FileLinker authentication."
      path="/auth/callback"
      noindex
    />
  );
}
