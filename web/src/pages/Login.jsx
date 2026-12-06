import React, { useState, useEffect, useRef } from 'react';
import { Form, Input, Button, Card, Typography, message } from 'antd';
import { UserOutlined, LockOutlined, CloudServerOutlined } from '@ant-design/icons';
import axios from 'axios';

const { Title, Text } = Typography;

export default function Login({ onLogin }) {
  const [loading, setLoading] = useState(false);
  const [form] = Form.useForm();
  const formRef = useRef(null);

  // 组件卸载/重新挂载时清空表单（防止浏览器自动填充缓存密码）
  useEffect(() => {
    return () => {
      form.resetFields();
    };
  }, [form]);

  // 聚焦时额外清理，应对浏览器自动填充
  const handleFocus = () => {
    setTimeout(() => {
      if (formRef.current) {
        const inputs = formRef.current.querySelectorAll('input');
        inputs.forEach((inp) => {
          if (inp.type === 'password') {
            inp.setAttribute('autocomplete', 'new-password');
            // 对抗 Chrome 的自动填充
            inp.value = '';
            inp.dispatchEvent(new Event('input', { bubbles: true }));
          }
        });
      }
    }, 100);
  };

  const handleSubmit = async (values) => {
    setLoading(true);
    try {
      const resp = await axios.post('/api/v1/auth/login', {
        username: values.username,
        password: values.password,
      });
      onLogin(resp.data.token, resp.data.user);
      message.success('登录成功');
    } catch (err) {
      message.error(err.response?.data?.error || '登录失败，请检查用户名和密码');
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
      <Card style={{ width: 420, borderRadius: 12, boxShadow: '0 8px 32px rgba(0,0,0,0.2)' }}>
        <div style={{ textAlign: 'center', marginBottom: 32 }}>
          <CloudServerOutlined style={{ fontSize: 48, color: '#1677ff' }} />
          <Title level={3} style={{ marginTop: 12, marginBottom: 4 }}>NexMonitor</Title>
          <Text type="secondary">IT基础设施集中监控平台</Text>
        </div>
        <div ref={formRef} onFocus={handleFocus}>
          <Form
            form={form}
            onFinish={handleSubmit}
            size="large"
            autoComplete="off"
          >
            <Form.Item name="username" rules={[{ required: true, message: '请输入用户名' }]}>
              <Input prefix={<UserOutlined />} placeholder="用户名" autoComplete="off" />
            </Form.Item>
            <Form.Item name="password" rules={[{ required: true, message: '请输入密码' }]}>
              <Input.Password prefix={<LockOutlined />} placeholder="密码" autoComplete="new-password" />
            </Form.Item>
            <Form.Item>
              <Button type="primary" htmlType="submit" loading={loading} block>
                登录
              </Button>
            </Form.Item>
          </Form>
        </div>
      </Card>
    </div>
  );
}
