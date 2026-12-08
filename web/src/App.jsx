import React, { useState, useEffect } from 'react';
import { Routes, Route, Navigate } from 'react-router-dom';
import axios from 'axios';
import AppLayout from './components/Layout';
import Dashboard from './pages/Dashboard';
import Assets from './pages/Assets';
import DataCenter from './pages/DataCenter';
import AlertCenter from './pages/AlertCenter';
import Topology from './pages/Topology';
import AgentManager from './pages/AgentManager';
import UserManagement from './pages/UserManagement';
import OrganizationManager from './pages/OrganizationManager';
import AuditLogs from './pages/AuditLogs';
import Login from './pages/Login';
import ForcePasswordChange from './pages/ForcePasswordChange';
import './styles/global.css';

class ErrorBoundary extends React.Component {
  constructor(props) {
    super(props);
    this.state = { hasError: false, errorInfo: null };
  }

  static getDerivedStateFromError(error) {
    return { hasError: true };
  }

  componentDidCatch(error, errorInfo) {
    console.error('[ErrorBoundary]', error, errorInfo);
    this.setState({ errorInfo: { error: error.message, stack: error.stack } });
  }

  render() {
    if (this.state.hasError) {
      return (
        <div style={{ padding: 40, textAlign: 'center', color: '#ff4d4f' }}>
          <h2>页面渲染出错</h2>
          <pre style={{ background: '#fff1f0', padding: 16, borderRadius: 8, textAlign: 'left', marginTop: 16 }}>
            {this.state.errorInfo?.error}
            {'\n\n'}
            {this.state.errorInfo?.stack}
          </pre>
          <p style={{ marginTop: 16 }}>
            <button onClick={() => window.location.reload()} style={{ padding: '8px 24px' }}>
              重新加载
            </button>
          </p>
        </div>
      );
    }
    return this.props.children;
  }
}

function App() {
  const [isAuthenticated, setIsAuthenticated] = useState(false);
  const [user, setUser] = useState(null);

  useEffect(() => {
    const token = localStorage.getItem('nexmonitor_token');
    if (token) {
      // 校验token是否过期
      try {
        const payload = JSON.parse(atob(token.split('.')[1]));
        const exp = payload.exp * 1000;
        if (Date.now() >= exp) {
          localStorage.removeItem('nexmonitor_token');
          delete axios.defaults.headers.common['Authorization'];
          setIsAuthenticated(false);
          return;
        }
        axios.defaults.headers.common['Authorization'] = `Bearer ${token}`;
        setIsAuthenticated(true);
        setUser(payload);
      } catch (e) {
        localStorage.removeItem('nexmonitor_token');
        setIsAuthenticated(false);
      }
    }

    // 全局响应拦截：401自动登出
    const interceptor = axios.interceptors.response.use(
      (res) => res,
      (err) => {
        if (err.response?.status === 401) {
          localStorage.removeItem('nexmonitor_token');
          delete axios.defaults.headers.common['Authorization'];
          setIsAuthenticated(false);
          setUser(null);
          window.location.reload();
        }
        return Promise.reject(err);
      }
    );
    return () => axios.interceptors.response.eject(interceptor);
  }, []);

  const handleLogin = (token, userData) => {
    localStorage.setItem('nexmonitor_token', token);
    axios.defaults.headers.common['Authorization'] = `Bearer ${token}`;
    setIsAuthenticated(true);
    setUser(userData);
  };

  const handleLogout = () => {
    localStorage.removeItem('nexmonitor_token');
    delete axios.defaults.headers.common['Authorization'];
    setIsAuthenticated(false);
    setUser(null);
  };

  if (!isAuthenticated) {
    return <Login onLogin={handleLogin} />;
  }

  // 首次登录/默认密码：强制修改密码后才能进入系统
  if (user?.must_change_password) {
    return <ForcePasswordChange user={user} onDone={handleLogout} />;
  }

  return (
    <ErrorBoundary>
      <AppLayout user={user} onLogout={handleLogout}>
        <Routes>
          <Route path="/" element={<Dashboard />} />
          <Route path="/assets" element={<Assets />} />
          <Route path="/datacenter" element={<DataCenter />} />
          <Route path="/alerts" element={<AlertCenter />} />
          <Route path="/topology" element={<Topology />} />
          <Route path="/agents" element={<AgentManager />} />
          <Route path="/users" element={<UserManagement />} />
          <Route path="/organizations" element={<OrganizationManager />} />
          <Route path="/audit" element={<AuditLogs />} />
          <Route path="*" element={<Navigate to="/" />} />
        </Routes>
      </AppLayout>
    </ErrorBoundary>
  );
}

export default App;
