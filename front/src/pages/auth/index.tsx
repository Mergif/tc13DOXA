import React from 'react';
import { useDoxa } from '../../context/DoxaContext';
import { AuthLayout } from './AuthLayout';
import { LoginPage } from './LoginPage';
import { ForgotPasswordPage } from './ForgotPasswordPage';
import { ResetPasswordPage } from './ResetPasswordPage';
import { VerifyAccountPage } from './VerifyAccountPage';
import { AccessDeniedPage } from './AccessDeniedPage';
import { RegisterPage } from './RegisterPage';

export const AuthRouter: React.FC = () => {
  const { authScreen } = useDoxa();

  return (
    <AuthLayout>
      {authScreen === 'login' && <LoginPage />}
      {authScreen === 'forgot' && <ForgotPasswordPage />}
      {authScreen === 'reset' && <ResetPasswordPage />}
      {authScreen === 'verify' && <VerifyAccountPage />}
      {authScreen === 'access_denied' && <AccessDeniedPage />}
      {authScreen === 'register' && <RegisterPage />}
    </AuthLayout>
  );
};
