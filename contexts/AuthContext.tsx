// contexts/AuthContext.tsx - Fixed TypeScript version
import React, { createContext, useContext, useEffect, useState } from 'react';
import { StorageService } from '../utils/storage';

// Types
interface User {
  name: string;
  email: string;
  phone: string;
}

interface AuthContextType {
  user: User | null;
  isAuthenticated: boolean;
  isLoading: boolean;
  networkError: boolean;
  login: (email: string, password: string) => Promise<void>;
  register: (userData: RegisterData) => Promise<void>;
  logout: () => Promise<void>;
  retryConnection: () => Promise<void>;
}

interface RegisterData {
  email: string;
  password: string;
  full_name?: string;
  phone?: string;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

export const useAuth = (): AuthContextType => {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return context;
};

interface AuthProviderProps {
  children: React.ReactNode;
}

export const AuthProvider: React.FC<AuthProviderProps> = ({ children }) => {
  const [user, setUser] = useState<User | null>(null);
  const [isAuthenticated, setIsAuthenticated] = useState<boolean>(false);
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [networkError, setNetworkError] = useState<boolean>(false);

  useEffect(() => {
    checkAuthStatus();
  }, []);

  const checkAuthStatus = async (): Promise<void> => {
    try {
      setIsLoading(true);
      setNetworkError(false);
      
      console.log('🔍 Checking authentication status...');
      
      // Check if we have a stored user
      const storedUser = await StorageService.getUser();
      console.log('📱 Stored user:', storedUser ? 'Found' : 'Not found');
      
      if (storedUser) {
        setUser(storedUser);
        setIsAuthenticated(true);
        console.log('👤 User authenticated from storage');
      } else {
        setUser(null);
        setIsAuthenticated(false);
        console.log('❌ No stored user data');
      }
    } catch (error) {
      console.error('❌ Auth check failed:', error);
      setUser(null);
      setIsAuthenticated(false);
      setNetworkError(true);
    } finally {
      setIsLoading(false);
      console.log('✅ Auth check completed');
    }
  };

  const retryConnection = async (): Promise<void> => {
    console.log('🔄 Retrying connection...');
    setNetworkError(false);
    await checkAuthStatus();
  };

  const login = async (email: string, password: string): Promise<void> => {
    try {
      setNetworkError(false);
      console.log('🔐 Attempting login for:', email);
      
      // Test network connection first
      const testResponse = await fetch('http://172.16.53.171:8000/health');
      if (!testResponse.ok) {
        throw new Error('Cannot connect to server');
      }
      
      // Make login request
      const response = await fetch('http://172.16.53.171:8000/api/auth/login', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({ email, password }),
      });

      if (!response.ok) {
        if (response.status === 401) {
          throw new Error('Invalid email or password');
        }
        throw new Error('Login failed');
      }

      const data = await response.json();
      
      if (data.success && data.user) {
        const localUser: User = {
          name: data.user.full_name || 'User',
          email: email,
          phone: data.user.phone || ''
        };
        
        // Save auth token
        if (data.access_token) {
          await StorageService.saveAuthToken(data.access_token);
        }
        
        setUser(localUser);
        setIsAuthenticated(true);
        await StorageService.saveUser(localUser);
        console.log('✅ Login successful');
      } else {
        throw new Error('Login response invalid');
      }
    } catch (error: unknown) {
      console.error('❌ Login failed:', error);
      
      const errorMessage = error instanceof Error ? error.message : 'Unknown error';
      
      if (errorMessage.includes('Network request failed') || 
          errorMessage.includes('fetch') ||
          errorMessage.includes('Cannot connect')) {
        setNetworkError(true);
        throw new Error('Cannot connect to server. Please check your internet connection.');
      } else if (errorMessage.includes('Invalid')) {
        throw new Error('Invalid email or password. Please check your credentials.');
      } else {
        throw new Error(errorMessage || 'Login failed. Please try again.');
      }
    }
  };

  const register = async (userData: RegisterData): Promise<void> => {
    try {
      setNetworkError(false);
      console.log('📝 Attempting registration for:', userData.email);
      
      // Test network connection first
      const testResponse = await fetch('http://172.16.53.171:8000/health');
      if (!testResponse.ok) {
        throw new Error('Cannot connect to server');
      }
      
      // Make registration request
      const response = await fetch('http://172.16.53.171:8000/api/auth/register', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify(userData),
      });

      if (!response.ok) {
        if (response.status === 400) {
          throw new Error('An account with this email already exists');
        }
        throw new Error('Registration failed');
      }

      const data = await response.json();
      
      if (data.success && data.user) {
        const localUser: User = {
          name: data.user.full_name || userData.full_name || 'User',
          email: userData.email,
          phone: data.user.phone || userData.phone || ''
        };
        
        // Save auth token
        if (data.access_token) {
          await StorageService.saveAuthToken(data.access_token);
        }
        
        setUser(localUser);
        setIsAuthenticated(true);
        await StorageService.saveUser(localUser);
        console.log('✅ Registration successful');
      } else {
        throw new Error('Registration response invalid');
      }
    } catch (error: unknown) {
      console.error('❌ Registration failed:', error);
      
      const errorMessage = error instanceof Error ? error.message : 'Unknown error';
      
      if (errorMessage.includes('Network request failed') || 
          errorMessage.includes('fetch') ||
          errorMessage.includes('Cannot connect')) {
        setNetworkError(true);
        throw new Error('Cannot connect to server. Please check your internet connection.');
      } else if (errorMessage.includes('already exists')) {
        throw new Error('An account with this email already exists. Please try logging in instead.');
      } else {
        throw new Error(errorMessage || 'Registration failed. Please try again.');
      }
    }
  };

  const logout = async (): Promise<void> => {
    try {
      console.log('🚪 Logging out...');
      await StorageService.clearAllData();
      setUser(null);
      setIsAuthenticated(false);
      setNetworkError(false);
      console.log('✅ Logout successful');
    } catch (error) {
      console.error('❌ Logout error:', error);
      // Force logout even if there's an error
      setUser(null);
      setIsAuthenticated(false);
      setNetworkError(false);
    }
  };

  const value: AuthContextType = {
    user,
    isAuthenticated,
    isLoading,
    networkError,
    login,
    register,
    logout,
    retryConnection,
  };

  return (
    <AuthContext.Provider value={value}>
      {children}
    </AuthContext.Provider>
  );
};