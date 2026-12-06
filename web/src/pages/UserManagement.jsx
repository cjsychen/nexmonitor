import React, { useState, useEffect } from 'react';
import {
  Table, Button, Tag, Space, Modal, Form, Input, Select, message, Popconfirm, Typography, Switch, Tooltip
} from 'antd';
import { PlusOutlined, ReloadOutlined, EditOutlined, DeleteOutlined, KeyOutlined } from '@ant-design/icons';
import axios from 'axios';
import { formatTime } from '../utils/formatTime';

const { Title } = Typography;

export default function UserManagement() {
  const [users, setUsers] = useState([]);
  const [orgs, setOrgs] = useState([]);
  const [loading, setLoading] = useState(false);
  const [modalOpen, setModalOpen] = useState(false);
  const [editingUser, setEditingUser] = useState(null);
  const [passwordModalOpen, setPasswordModalOpen] = useState(false);
  const [passwordUserId, setPasswordUserId] = useState(null);
  const [form] = Form.useForm();
  const [passwordForm] = Form.useForm();

  const fetchData = async () => {
    setLoading(true);
    try {
      const [usersRes, orgsRes] = await Promise.all([
        axios.get('/api/v1/users/'),
        axios.get('/api/v1/assets/organizations'),
      ]);
      setUsers(usersRes.data || []);
      setOrgs(orgsRes.data || []);
    } catch (e) {
      message.error('获取数据失败');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { fetchData(); }, []);

  const handleCreate = () => {
    setEditingUser(null);
    form.resetFields();
    form.setFieldsValue({ role: 'viewer', status: 'active' });
    setModalOpen(true);
  };

  const handleEdit = (record) => {
    setEditingUser(record);
    form.resetFields();
    form.setFieldsValue({
      username: record.username,
      display_name: record.display_name,
      email: record.email,
      phone: record.phone,
      role: record.role,
      org_id: record.org_id,
      status: record.status,
    });
    setModalOpen(true);
  };

  const handleSubmit = async () => {
    const values = await form.validateFields();
    try {
      if (editingUser) {
        // 编辑时分离密码和其他字段
        const { username, password, ...updateData } = values;
        // 如果填写了新密码，同时调用改密接口
        if (password && password.trim()) {
          // 验证密码强度（编辑时可选的，但填了就要校验）
          await axios.put(`/api/v1/users/${editingUser.id}/password`, { password });
        }
        await axios.put(`/api/v1/users/${editingUser.id}`, updateData);
        message.success('用户信息已更新');
      } else {
        await axios.post('/api/v1/users/', values);
        message.success('用户创建成功');
      }
      setModalOpen(false);
      fetchData();
    } catch (e) {
      message.error(e.response?.data?.error || '操作失败');
    }
  };

  const handleDelete = async (id) => {
    try {
      await axios.delete(`/api/v1/users/${id}`);
      message.success('用户已删除');
      fetchData();
    } catch (e) {
      message.error(e.response?.data?.error || '删除失败');
    }
  };

  const handleToggleStatus = async (id, currentStatus) => {
    const newStatus = currentStatus === 'active' ? 'disabled' : 'active';
    try {
      await axios.put(`/api/v1/users/${id}/status`, { status: newStatus });
      message.success(`用户已${newStatus === 'active' ? '启用' : '禁用'}`);
      fetchData();
    } catch (e) {
      message.error(e.response?.data?.error || '操作失败');
    }
  };

  const handleChangePassword = (userId) => {
    setPasswordUserId(userId);
    passwordForm.resetFields();
    setPasswordModalOpen(true);
  };

  const handlePasswordSubmit = async () => {
    const values = await passwordForm.validateFields();
    try {
      await axios.put(`/api/v1/users/${passwordUserId}/password`, { password: values.password });
      message.success('密码修改成功');
      setPasswordModalOpen(false);
    } catch (e) {
      message.error(e.response?.data?.error || '修改失败');
    }
  };

  const roleMap = { admin: { color: 'red', label: '管理员' }, operator: { color: 'blue', label: '运维' }, viewer: { color: 'default', label: '只读' } };

  const columns = [
    { title: 'ID', dataIndex: 'id', key: 'id', width: 60 },
    { title: '用户名', dataIndex: 'username', key: 'username', width: 120 },
    { title: '显示名', dataIndex: 'display_name', key: 'display_name', width: 120 },
    { title: '角色', dataIndex: 'role', key: 'role', width: 80,
      render: (v) => <Tag color={roleMap[v]?.color}>{roleMap[v]?.label || v}</Tag> },
    { title: '邮箱', dataIndex: 'email', key: 'email', width: 180, render: (v) => v || '-' },
    { title: '电话', dataIndex: 'phone', key: 'phone', width: 130, render: (v) => v || '-' },
    { title: '所属组织', dataIndex: 'org_id', key: 'org', width: 120,
      render: (v) => { const org = orgs.find((o) => o.id === v); return org?.name || '-'; } },
    { title: '状态', dataIndex: 'status', key: 'status', width: 80,
      render: (v) => <Tag color={v === 'active' ? 'green' : 'red'}>{v === 'active' ? '正常' : '禁用'}</Tag> },
    { title: '创建时间', dataIndex: 'created_at', key: 'created_at', width: 170,
      render: (v) => formatTime(v) },
    { title: '操作', key: 'actions', width: 180, fixed: 'right',
      render: (_, r) => (
        <Space size={0}>
          <Tooltip title="编辑"><Button type="link" size="small" icon={<EditOutlined />} onClick={() => handleEdit(r)} /></Tooltip>
          <Tooltip title="改密"><Button type="link" size="small" icon={<KeyOutlined />} onClick={() => handleChangePassword(r.id)} /></Tooltip>
          {r.username !== 'admin' && (
            <Popconfirm title={`确认${r.status === 'active' ? '禁用' : '启用'}此用户?`} onConfirm={() => handleToggleStatus(r.id, r.status)}>
              <Tooltip title={r.status === 'active' ? '禁用' : '启用'}>
                <Switch size="small" checked={r.status === 'active'} />
              </Tooltip>
            </Popconfirm>
          )}
          {r.username !== 'admin' && (
            <Popconfirm title="确认删除此用户?" onConfirm={() => handleDelete(r.id)}>
              <Button type="link" danger size="small" icon={<DeleteOutlined />} />
            </Popconfirm>
          )}
        </Space>
      )},
  ];

  return (
    <div>
      <Space style={{ marginBottom: 16 }}>
        <Title level={4} style={{ margin: 0, marginRight: 16 }}>用户管理</Title>
        <Button type="primary" icon={<PlusOutlined />} onClick={handleCreate}>新建用户</Button>
        <Button icon={<ReloadOutlined />} onClick={fetchData}>刷新</Button>
      </Space>
      <div style={{ marginBottom: 12, color: '#888' }}>
        共 {users.length} 个用户 | 正常: {users.filter((u) => u.status === 'active').length} | 禁用: {users.filter((u) => u.status === 'disabled').length}
      </div>
      <Table dataSource={users} columns={columns} rowKey="id" loading={loading} pagination={{ pageSize: 20 }} scroll={{ x: 1200 }} />

      {/* 创建/编辑用户 */}
      <Modal
        title={editingUser ? '编辑用户' : '新建用户'}
        open={modalOpen}
        onCancel={() => setModalOpen(false)}
        onOk={handleSubmit}
        destroyOnClose
        width={520}
      >
        <Form form={form} layout="vertical" style={{ marginTop: 16 }}>
          <Form.Item name="username" label="用户名" rules={[{ required: !editingUser, message: '请输入用户名' }]}>
            <Input placeholder="登录用户名" disabled={!!editingUser} />
          </Form.Item>
          <Form.Item name="password" label={editingUser ? '新密码（不填则不修改）' : '密码'} rules={[
            { required: !editingUser, message: '请输入密码' },
            { validator: (_, value) => {
              if (!value) return Promise.resolve(); // 编辑模式下允许为空
              if (value.length < 12) return Promise.reject('密码至少12位');
              if (!/[A-Z]/.test(value)) return Promise.reject('至少包含1个大写字母');
              if (!/[a-z]/.test(value)) return Promise.reject('至少包含1个小写字母');
              if (!/\d/.test(value)) return Promise.reject('至少包含1个数字');
              if (!/[!@#$%^&*()_+\-=\[\]{};':"\\|,.<>\/?~`]/.test(value)) return Promise.reject('至少包含1个特殊字符');
              return Promise.resolve();
            }},
          ]}>
            <Input.Password placeholder={editingUser ? '留空则不修改密码，填写则需满足强度要求' : '至少12位，含大小写字母+数字+特殊字符'} />
          </Form.Item>
          <Form.Item name="display_name" label="显示名称">
            <Input placeholder="用于页面显示" />
          </Form.Item>
          <Space style={{ display: 'flex' }} size={16}>
            <Form.Item name="email" label="邮箱" style={{ flex: 1 }}>
              <Input placeholder="email@example.com" />
            </Form.Item>
            <Form.Item name="phone" label="电话" style={{ flex: 1 }}>
              <Input placeholder="手机号" />
            </Form.Item>
          </Space>
          <Space style={{ display: 'flex' }} size={16}>
            <Form.Item name="role" label="角色" rules={[{ required: true }]} style={{ flex: 1 }}>
              <Select
                options={[
                  { value: 'admin', label: '管理员 - 全部权限' },
                  { value: 'operator', label: '运维 - 查看+操作' },
                  { value: 'viewer', label: '只读 - 仅查看' },
                ]}
              />
            </Form.Item>
            <Form.Item name="org_id" label="所属组织" style={{ flex: 1 }}>
              <Select
                placeholder="不限"
                allowClear
                options={orgs.map((o) => ({ value: o.id, label: o.name }))}
              />
            </Form.Item>
          </Space>
        </Form>
      </Modal>

      {/* 修改密码 */}
      <Modal
        title="修改密码"
        open={passwordModalOpen}
        onCancel={() => setPasswordModalOpen(false)}
        onOk={handlePasswordSubmit}
        destroyOnClose
      >
        <Form form={passwordForm} layout="vertical" style={{ marginTop: 16 }}>
          <Form.Item name="password" label="新密码" rules={[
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
    </div>
  );
}
