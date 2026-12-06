import React, { useState } from 'react';
import { Form, Input, Button, Card, Typography, message, Space } from 'antd';
import { LockOutlined, SafetyOutlined } from '@ant-design/icons';
import axios from 'axios';

const { Title, Text } = Typography;

/**
 * 强制修改密码页：默认管理员首次登录时展示，
 * 修改成功后由父组件登出，要求使用新密码重新登录。
 */
export default function ForcePasswordChange({ user, onDone }) {
  const [loading, setLoading] = useState(false);
  const [form] = Form.useForm();

  const handleSubmit = async (values) => {
    setLoading(true);
    try {
      await axios.put('/api/v1/users/me/password', {
        old_password: values.old_password,
        password: values.new_password,
      });
      message.success('密码修改成功，请使用新密码重新登录');
      if (onDone) onDone();
    } catch (err) {
      message.error(err.response?.data?.error || '密码修改失败');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div style={{
      minHeight: '100vh',
      display: 'flex',
      justifyContent: 'center',
      alignItems: 'center',
      background: 'linear-gradient(135deg, #667eea 0%, #764ba2 100%)',
    }}>
      <Card style={{ width: 460, borderRadius: 12, boxShadow: '0 8px 32px rgba(0,0,0,0.2)' }}>
        <div style={{ textAlign: 'center', marginBottom: 24 }}>
          <SafetyOutlined style={{ fontSize: 44, color: '#faad14' }} />
          <Title level={4} style={{ marginTop: 12, marginBottom: 4 }}>首次登录需修改密码</Title>
          <Text type="secondary">
            当前账户仍使用默认密码，请先设置新密码后再使用系统
          </Text>
        </div>
        <Form form={form} layout="vertical" onFinish={handleSubmit} size="large" autoComplete="off">
          <Form.Item label="用户名">
            <Input value={user?.username || ''} disabled />
          </Form.Item>
          <Form.Item
            name="old_password"
            label="当前密码"
            rules={[{ required: true, message: '请输入当前密码' }]}
          >
            <Input.Password prefix={<LockOutlined />} placeholder="默认密码" autoComplete="current-password" />
          </Form.Item>
          <Form.Item
            name="new_password"
            label="新密码"
            rules={[
              { required: true, message: '请输入新密码' },
              { min: 12, message: '密码至少12位' },
              { pattern: /[A-Z]/, message: '至少包含1个大写字母' },
              { pattern: /[a-z]/, message: '至少包含1个小写字母' },
              { pattern: /\d/, message: '至少包含1个数字' },
              { pattern: /[!@#$%^&*()_+\-=\[\]{};':"\\|,.<>\/?~`]/, message: '至少包含1个特殊字符' },
            ]}
          >
            <Input.Password prefix={<LockOutlined />} placeholder="至少12位，含大小写字母+数字+特殊字符" autoComplete="new-password" />
          </Form.Item>
          <Form.Item
            name="confirm_password"
            label="确认新密码"
            dependencies={['new_password']}
            rules={[
              { required: true, message: '请再次输入新密码' },
              ({ getFieldValue }) => ({
                validator(_, value) {
                  if (!value || getFieldValue('new_password') === value) {
                    return Promise.resolve();
                  }
                  return Promise.reject(new Error('两次输入的密码不一致'));
                },
              }),
            ]}
          >
            <Input.Password prefix={<LockOutlined />} placeholder="再次输入新密码" autoComplete="new-password" />
          </Form.Item>
          <Form.Item>
            <Space style={{ width: '100%', justifyContent: 'space-between' }}>
              <Button type="primary" htmlType="submit" loading={loading}>
                修改密码并重新登录
              </Button>
              <Button onClick={() => onDone && onDone()}>退出登录</Button>
            </Space>
          </Form.Item>
        </Form>
      </Card>
    </div>
  );
}