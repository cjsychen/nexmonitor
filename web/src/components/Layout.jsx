import React, { useState, useEffect } from 'react';
import { Layout, Menu, Avatar, Dropdown, Badge, Space, Typography, Modal, Form, Input, Button, message, notification, Tag, Tooltip } from 'antd';
import { useNavigate, useLocation } from 'react-router-dom';
import axios from 'axios';
import {
  DashboardOutlined,
  DesktopOutlined,
  AlertOutlined,
  ApartmentOutlined,
  CloudServerOutlined,
  UserOutlined,
  TeamOutlined,
  LogoutOutlined,
  BellOutlined,
  KeyOutlined,
  ShareAltOutlined,
  SoundOutlined,
  AudioMutedOutlined,
  FileSearchOutlined,
  ClusterOutlined,
} from '@ant-design/icons';
import useSocket from '../hooks/useSocket';

const { Header, Sider, Content } = Layout;
const { Text } = Typography;

const menuItems = [
  { key: '/', icon: <DashboardOutlined />, label: '监控大屏' },
  { key: '/organizations', icon: <ApartmentOutlined />, label: '组织架构' },
  { key: '/agents', icon: <KeyOutlined />, label: 'Agent管理' },
  { key: '/assets', icon: <DesktopOutlined />, label: '资产管理' },
  { key: '/datacenter', icon: <ClusterOutlined />, label: '机房监控' },
  { key: '/topology', icon: <ShareAltOutlined />, label: '网络拓扑' },
  { key: '/alerts', icon: <AlertOutlined />, label: '告警中心' },
];

// 告警提示音（Web Audio，无需静态音频文件）
function playBeep() {
  try {
    const Ctx = window.AudioContext || window.webkitAudioContext;
    if (!Ctx) return;
    const ctx = new Ctx();
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = 'sine';
    osc.frequency.value = 880;
    gain.gain.setValueAtTime(0.15, ctx.currentTime);
    gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.4);
    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start();
    osc.stop(ctx.currentTime + 0.4);
    osc.onended = () => ctx.close();
  } catch (e) {
    // 浏览器未授权音频时静默忽略
  }
}

export default function AppLayout({ children, user, onLogout }) {
  const navigate = useNavigate();
  const location = useLocation();
  const [alertCount, setAlertCount] = useState(0);
  const [profileModalOpen, setProfileModalOpen] = useState(false);
  const [passwordModalOpen, setPasswordModalOpen] = useState(false);
  const [profileLoading, setProfileLoading] = useState(false);
  const [passwordLoading, setPasswordLoading] = useState(false);
  const [profileForm] = Form.useForm();
  const [passwordForm] = Form.useForm();

  // WebSocket 实时连接
  const token = localStorage.getItem('nexmonitor_token');
  const { socket, connected } = useSocket(token);
  const [soundEnabled, setSoundEnabled] = useState(
    () => localStorage.getItem('nexmonitor_sound') !== 'off'
  );

  const toggleSound = () => {
    setSoundEnabled((prev) => {
      const next = !prev;
      localStorage.setItem('nexmonitor_sound', next ? 'on' : 'off');
      return next;
    });
  };

  useEffect(() => {
    const fetchAlertCount = async () => {
      try {
        const resp = await axios.get('/api/v1/alerts/stats');
        setAlertCount(resp.data.triggered || 0);
      } catch (e) {
        // 静默失败
      }
    };
    fetchAlertCount();
    const timer = setInterval(fetchAlertCount, 30000); // 每30秒刷新
    return () => clearInterval(timer);
  }, []);

  // 实时告警 / 资产状态订阅（保留轮询作为兜底）
  useEffect(() => {
    if (!socket) return;

    const handleAlert = (data) => {
      const ev = data?.event || {};
      axios.get('/api/v1/alerts/stats')
        .then((resp) => setAlertCount(resp.data.triggered || 0))
        .catch(() => {});
      if (soundEnabled) playBeep();

      const severity = ev.severity || data.severity || 'warning';
      const isRecovery = ev.status === 'resolved';
      const isEscalation = ev.is_escalation;
      const title = isRecovery ? '告警恢复' : (isEscalation ? '告警升级' : '新告警');
      const desc = ev.title || '';
      const key = `alert-${ev.id || data.id || Date.now()}`;
      if (severity === 'critical') {
        notification.error({ message: title, description: desc, key, duration: 6 });
      } else if (severity === 'warning') {
        notification.warning({ message: title, description: desc, key, duration: 6 });
      } else {
        notification.info({ message: title, description: desc, key, duration: 6 });
      }
      window.dispatchEvent(new CustomEvent('nexmonitor:alert', { detail: data }));
    };

    const handleAssetStatus = (data) => {
      window.dispatchEvent(new CustomEvent('nexmonitor:asset-status', { detail: data }));
    };

    const handleAgentStatus = (data) => {
      window.dispatchEvent(new CustomEvent('nexmonitor:agent-status', { detail: data }));
    };

    socket.on('alert_notification', handleAlert);
    socket.on('asset_status_change', handleAssetStatus);
    socket.on('agent_status_change', handleAgentStatus);
    return () => {
      socket.off('alert_notification', handleAlert);
      socket.off('asset_status_change', handleAssetStatus);
      socket.off('agent_status_change', handleAgentStatus);
    };
  }, [socket, soundEnabled]);

  // 基础菜单 + admin 专属菜单
  const allMenuItems = [
    ...menuItems,
    ...(user?.role === 'admin'
      ? [
          { key: '/users', icon: <TeamOutlined />, label: '用户管理' },
          { key: '/audit', icon: <FileSearchOutlined />, label: '操作审计' },
        ]
      : []),
  ];

  // 打开个人设置：加载自己的信息
  const handleOpenProfile = async () => {
    try {
      const resp = await axios.get('/api/v1/users/me');
      const u = resp.data;
      profileForm.setFieldsValue({
        display_name: u.display_name || '',
        email: u.email || '',
        phone: u.phone || '',
      });
    } catch (e) {
      message.error('获取个人信息失败');
    }
    setProfileModalOpen(true);
  };

  // 提交个人资料
  const handleProfileSubmit = async () => {
    const values = await profileForm.validateFields();
    setProfileLoading(true);
    try {
      await axios.put('/api/v1/users/me', {
        display_name: values.display_name,
        email: values.email,
        phone: values.phone,
      });
      message.success('个人设置已更新');
      setProfileModalOpen(false);
    } catch (e) {
      message.error(e.response?.data?.error || '更新失败');
    } finally {
      setProfileLoading(false);
    }
  };

  // 打开修改密码
  const handleOpenPassword = () => {
    setProfileModalOpen(false);
    passwordForm.resetFields();
    setPasswordModalOpen(true);
  };

  // 提交修改密码
  const handlePasswordSubmit = async () => {
    const values = await passwordForm.validateFields();
    setPasswordLoading(true);
    try {
      await axios.put('/api/v1/users/me/password', {
        old_password: values.old_password,
        password: values.new_password,
      });
      message.success('密码修改成功，请重新登录');
      setPasswordModalOpen(false);
      setTimeout(() => onLogout(), 1500);
    } catch (e) {
      message.error(e.response?.data?.error || '修改失败');
    } finally {
      setPasswordLoading(false);
    }
  };

  const userMenu = {
    items: [
      { key: 'profile', icon: <UserOutlined />, label: '个人设置' },
      { type: 'divider' },
      { key: 'logout', icon: <LogoutOutlined />, label: '退出登录', danger: true },
    ],
    onClick: ({ key }) => {
      if (key === 'profile') handleOpenProfile();
      if (key === 'logout') onLogout();
    },
  };

  return (
    <Layout style={{ minHeight: '100vh' }}>
      <Sider
        theme="dark"
        width={220}
        style={{
          overflow: 'auto',
          height: '100vh',
          position: 'fixed',
          left: 0,
          top: 0,
          bottom: 0,
        }}
      >
        <div style={{
          height: 64,
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          borderBottom: '1px solid rgba(255,255,255,0.1)',
        }}>
          <Space>
            <CloudServerOutlined style={{ color: '#1677ff', fontSize: 24 }} />
            <Text strong style={{ color: '#fff', fontSize: 18 }}>NexMonitor</Text>
          </Space>
        </div>
        <Menu
          theme="dark"
          mode="inline"
          selectedKeys={[location.pathname]}
          items={allMenuItems}
          onClick={({ key }) => navigate(key)}
          style={{ marginTop: 8 }}
        />
      </Sider>

      <Layout style={{ marginLeft: 220 }}>
        <Header style={{
          background: '#fff',
          padding: '0 24px',
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          boxShadow: '0 1px 4px rgba(0,0,0,0.08)',
          position: 'sticky',
          top: 0,
          zIndex: 10,
        }}>
          <Text strong style={{ fontSize: 16 }}>
            IT基础设施集中监控平台
          </Text>
          <Space size={16}>
            <Tooltip title={connected ? '实时连接正常' : '实时连接已断开，正在重连'}>
              <Tag color={connected ? 'green' : 'red'} style={{ margin: 0 }}>
                {connected ? '实时' : '离线'}
              </Tag>
            </Tooltip>
            <Tooltip title={soundEnabled ? '关闭告警音' : '开启告警音'}>
              <Button
                type="text"
                size="small"
                icon={soundEnabled ? <SoundOutlined /> : <AudioMutedOutlined />}
                onClick={toggleSound}
              />
            </Tooltip>
            <Badge count={alertCount} size="small" overflowCount={99}>
              <BellOutlined
                style={{ fontSize: 18, cursor: 'pointer' }}
                onClick={() => navigate('/alerts')}
              />
            </Badge>
            <Dropdown menu={userMenu} placement="bottomRight">
              <Space style={{ cursor: 'pointer' }}>
                <Avatar size="small" icon={<UserOutlined />} style={{ backgroundColor: '#1677ff' }} />
                <Text>{user?.username || '管理员'}</Text>
              </Space>
            </Dropdown>
          </Space>
        </Header>

        <Content style={{ margin: 24, minHeight: 280 }}>
          {children}
        </Content>
      </Layout>

      {/* 个人设置 Modal */}
      <Modal
        title="个人设置"
        open={profileModalOpen}
        onCancel={() => setProfileModalOpen(false)}
        onOk={handleProfileSubmit}
        confirmLoading={profileLoading}
        destroyOnClose
        footer={[
          <Button key="password" onClick={handleOpenPassword}>修改密码</Button>,
          <Button key="cancel" onClick={() => setProfileModalOpen(false)}>取消</Button>,
          <Button key="submit" type="primary" loading={profileLoading} onClick={handleProfileSubmit}>保存</Button>,
        ]}
      >
        <Form form={profileForm} layout="vertical" style={{ marginTop: 16 }}>
          <Form.Item label="用户名">
            <Input value={user?.username || ''} disabled />
          </Form.Item>
          <Form.Item name="display_name" label="显示名称">
            <Input placeholder="用于页面显示" />
          </Form.Item>
          <Form.Item name="email" label="邮箱">
            <Input placeholder="email@example.com" />
          </Form.Item>
          <Form.Item name="phone" label="电话">
            <Input placeholder="手机号" />
          </Form.Item>
        </Form>
      </Modal>

      {/* 修改密码 Modal */}
      <Modal
        title="修改密码"
        open={passwordModalOpen}
        onCancel={() => setPasswordModalOpen(false)}
        onOk={handlePasswordSubmit}
        confirmLoading={passwordLoading}
        destroyOnClose
      >
        <Form form={passwordForm} layout="vertical" style={{ marginTop: 16 }}>
          <Form.Item name="old_password" label="旧密码" rules={[{ required: true, message: '请输入旧密码' }]}>
            <Input.Password placeholder="输入当前密码" />
          </Form.Item>
          <Form.Item name="new_password" label="新密码" rules={[
            { required: true, message: '请输入新密码' },
            { min: 12, message: '密码至少12位' },
            { pattern: /[A-Z]/, message: '至少包含1个大写字母' },
            { pattern: /[a-z]/, message: '至少包含1个小写字母' },
            { pattern: /\d/, message: '至少包含1个数字' },
            { pattern: /[!@#$%^&*()_+\-=\[\]{};':"\\|,.<>\/?~`]/, message: '至少包含1个特殊字符' },
          ]}>
            <Input.Password placeholder="至少12位，含大小写字母+数字+特殊字符" />
          </Form.Item>
        </Form>
      </Modal>
    </Layout>
  );
}
