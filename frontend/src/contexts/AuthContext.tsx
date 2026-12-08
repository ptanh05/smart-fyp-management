import React, { createContext, useContext, useState, useEffect, useRef, useCallback, type ReactNode } from 'react';
import { apiService } from '../services/api';
import type { UserType, Student, Supervisor, CommitteeMember, ExternalExaminer } from '../types';

interface AuthContextType {
  user: Student | Supervisor | CommitteeMember | ExternalExaminer | null;
  userType: UserType | null;
  loading: boolean;
  login: (token: string, refreshToken: string, userType: UserType) => void;
  logout: () => void;
  refreshUser: () => Promise<void>;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

export const AuthProvider: React.FC<{ children: ReactNode }> = ({ children }) => {
  const [user, setUser] = useState<Student | Supervisor | CommitteeMember | ExternalExaminer | null>(null);
  const [userType, setUserType] = useState<UserType | null>(null);
  const [loading, setLoading] = useState(true);
  const loggingOutRef = useRef(false);

  const clearClientSession = useCallback(() => {
    localStorage.removeItem('access_token');
    localStorage.removeItem('refresh_token');
    localStorage.removeItem('user_type');
    // Dữ liệu theo phiên của người dùng trước, không để lọt sang tài khoản khác trên máy dùng chung.
    localStorage.removeItem('supervisor_selected_batch_id');
    setUser(null);
    setUserType(null);
  }, []);

  const login = (token: string, refreshTokenOrType: string | UserType, type?: UserType) => {
    loggingOutRef.current = false;
    const actualUserType = (type ? type : refreshTokenOrType) as UserType;
    localStorage.setItem('access_token', token);
    localStorage.removeItem('refresh_token');
    localStorage.setItem('user_type', actualUserType);
    setUserType(actualUserType);
    refreshUser();
  };

  const logout = useCallback(() => {
    if (loggingOutRef.current) return;
    loggingOutRef.current = true;
    clearClientSession();
    void apiService.logout().finally(() => {
      loggingOutRef.current = false;
    });
  }, [clearClientSession]);

  const refreshUser = useCallback(async () => {
    try {
      const type = localStorage.getItem('user_type') as UserType;
      const token = localStorage.getItem('access_token');
      if (!type || !token || !['student', 'supervisor', 'committee_member', 'external_examiner'].includes(type)) {
        if (type || token) {
          clearClientSession();
        } else {
          setUser(null);
          setUserType(null);
        }
        setLoading(false);
        return;
      }

      setUserType(type);
      let userData: Student | Supervisor | CommitteeMember | ExternalExaminer;

      switch (type) {
        case 'student':
          userData = await apiService.getStudentProfile();
          break;
        case 'supervisor':
          userData = await apiService.getSupervisorProfile();
          break;
        case 'committee_member':
          userData = await apiService.getCommitteeMemberProfile();
          break;
        case 'external_examiner':
          userData = await apiService.getExternalProfile();
          break;
        default:
          throw new Error('Invalid user type');
      }

      setUser(userData);
    } catch (error) {
      console.error('Failed to fetch user:', error);
      clearClientSession();
    } finally {
      setLoading(false);
    }
  }, [clearClientSession]);

  useEffect(() => {
    refreshUser();
  }, [refreshUser]);

  useEffect(() => {
    const handleSessionExpired = () => {
      clearClientSession();
      setLoading(false);
    };
    window.addEventListener('auth:session-expired', handleSessionExpired);
    return () => window.removeEventListener('auth:session-expired', handleSessionExpired);
  }, [clearClientSession]);

  return (
    <AuthContext.Provider value={{ user, userType, loading, login, logout, refreshUser }}>
      {children}
    </AuthContext.Provider>
  );
};

export const useOptionalAuth = () => useContext(AuthContext);

export const useAuth = () => {
  const context = useContext(AuthContext);
  if (context === undefined) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return context;
};
