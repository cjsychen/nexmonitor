import React, { useState, useEffect } from 'react';
import { Table, Button, Tag, Space, Modal, Form, Input, Select, message, Popconfirm, Typography, Tooltip } from 'antd';
import { PlusOutlined, ReloadOutlined, DeleteOutlined, EditOutlined, CopyOutlined, SyncOutlined, KeyOutlined } from '@ant-design/icons';
import axios from 'axios';
import { formatTime } from '../utils/formatTime';

const { Title } = Typography;

export default function AgentManager() {
  const [agents, setAgents] = useState([]);
  const [orgs, setOrgs] = useState([]);
  const [loading, setLoading] = useState(false);
  const [modalOpen, setModalOpen] = useState(false);
  const [editModalOpen, setEditModalOpen] = useState(false);
  const [editingAgent, setEditingAgent] = useState(null);
  const [form] = Form.useForm();
  const [editForm] = Form.useForm();

  const fetchData = async () => {
    setLoading(true);
    try {
      const [agentsRes, orgsRes] = await Promise.all([
        axios.get('/api/v1/agents/'),
        axios.get('/api/v1/assets/organizations'),
      ]);
      const agentsList = agentsRes.data || [];
      // 按组织机构 ID 排序，同组织的 agent 连续排列
      agentsList.sort((a, b) => a.org_id - b.org_id || a.id - b.id);
      setAgents(agentsList);
      setOrgs(orgsRes.data || []);
    } catch (e) {
      message.error('获取数据失败');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { fetchData(); const t = setInterval(fetchData, 15000); return () => clearInterval(t); }, []);

  // 服务端 Agent 上下线推送：立即更新列表状态，无需等待下一次轮询
  useEffect(() => {
    const handler = (e) => {
      const { agent_key, status } = e.detail || {};
      if (!agent_key || !status) return;
      setAgents((prev) => prev.map((a) => (
        a.agent_key === agent_key ? { ...a, status } : a
      )));
    };
    window.addEventListener('nexmonitor:agent-status', handler);
    return () => window.removeEventListener('nexmonitor:agent-status', handler);
  }, []);

  const handleRegister = () => {
    form.resetFields();
    setModalOpen(true);
  };

  const handleSubmit = async () => {
    const values = await form.validateFields();
    try {
      const res = await axios.post('/api/v1/agents/register', values);
      message.success(
        <span>
          注册成功！Agent Key: <b style={{ color: '#1677ff' }}>{res.data.agent_key}</b>
          <br /><small>请将此 Key 配置到 Agent 的 agent_config.json 中</small>
        </span>,
        6
      );
      setModalOpen(false);
      fetchData();
    } catch (e) {
      message.error(e.response?.data?.error || '注册失败');
    }
  };

  const handleEdit = (record) => {
    setEditingAgent(record);
    editForm.setFieldsValue({
      hostname: record.hostname,
      ip_address: record.ip_address,
      org_id: record.org_id,
    });
    setEditModalOpen(true);
  };

  const handleEditSubmit = async () => {
    const values = await editForm.validateFields();
    try {
      await axios.put(`/api/v1/agents/${editingAgent.id}`, values);
      message.success('更新成功');
      setEditModalOpen(false);
      fetchData();
    } catch (e) {
      message.error(e.response?.data?.error || '更新失败');
    }
  };

  const handleDelete = async (id) => {
    try {
      await axios.delete(`/api/v1/agents/${id}`);
      message.success('已注销');
      fetchData();
    } catch (e) {}
  };

  const handleRegenerateKey = async (id) => {
    Modal.confirm({
      title: '重新生成 Agent Key',
      content: '重新生成后，旧的 Key 将立即失效，Agent 需要更新配置才能继续工作。确认继续？',
      okText: '确认生成',
      cancelText: '取消',
      okType: 'danger',
      onOk: async () => {
        try {
          const res = await axios.post(`/api/v1/agents/${id}/regenerate-key`);
          message.success(
            <span>
              新 Key: <b style={{ color: '#1677ff' }}>{res.data.agent_key}</b>
              <br /><small>请在 Agent 端更新 agent_config.json</small>
            </span>,
            8
          );
          fetchData();
        } catch (e) {
          message.error(e.response?.data?.error || '生成失败');
        }
      },
    });
  };

  const fallbackCopy = (text) => {
    const textarea = document.createElement('textarea');
    textarea.value = text;
    textarea.style.position = 'fixed';
    textarea.style.left = '-9999px';
    textarea.style.top = '-9999px';
    document.body.appendChild(textarea);
    textarea.focus();
    textarea.select();
    try {
      document.execCommand('copy');
      message.success('已复制到剪贴板');
    } catch (e) {
      message.error('复制失败，请手动复制');
    }
    document.body.removeChild(textarea);
  };

  const handleCopyKey = (key) => {
    if (navigator.clipboard && window.isSecureContext) {
      navigator.clipboard.writeText(key).then(
        () => message.success('已复制到剪贴板'),
        () => fallbackCopy(key)
      );
    } else {
      fallbackCopy(key);
    }
  };

  const columns = [
    {
      title: 'Agent Key', dataIndex: 'agent_key', key: 'key', width: 180,
      render: (v) => (
        <Space size={0}>
          <code style={{ background: '#f5f5f5', padding: '2px 6px', borderRadius: 4, fontSize: 13 }}>{v}</code>
          <Tooltip title="复制 Key"><Button type="link" size="small" icon={<CopyOutlined />} onClick={() => handleCopyKey(v)} /></Tooltip>
        </Space>
      ),
    },
    { title: '所属工厂', dataIndex: 'org_id', key: 'org', width: 120,
      render: (v) => {
        const org = orgs.find((o) => o.id === v);
        return <Tag color="blue">{org?.name || v}</Tag>;
      },
    },
    { title: '主机名', dataIndex: 'hostname', key: 'hostname', width: 160, render: (v) => v || '-' },
    { title: 'IP地址', dataIndex: 'ip_address', key: 'ip', width: 150, render: (v) => v || '-' },
    { title: '版本', dataIndex: 'version', key: 'version', width: 80, render: (v) => v || '-' },
    { title: '状态', dataIndex: 'status', key: 'status', width: 80,
      render: (v) => <Tag color={v === 'online' ? 'green' : 'red'}>{v === 'online' ? '在线' : '离线'}</Tag> },
    { title: '最后心跳', dataIndex: 'last_heartbeat', key: 'heartbeat', width: 180,
      render: (v) => formatTime(v) },
    { title: '操作', key: 'actions', width: 160, fixed: 'right',
      render: (_, r) => (
        <Space size={0}>
          <Tooltip title="编辑"><Button type="link" size="small" icon={<EditOutlined />} onClick={() => handleEdit(r)} /></Tooltip>
          <Tooltip title="重新生成 Key">
            <Button type="link" size="small" icon={<SyncOutlined />} onClick={() => handleRegenerateKey(r.id)} style={{ color: '#fa8c16' }} />
          </Tooltip>
          <Popconfirm title="确认注销此Agent? 注销后该Agent将无法上报数据" onConfirm={() => handleDelete(r.id)}>
            <Button type="link" danger size="small" icon={<DeleteOutlined />} />
          </Popconfirm>
        </Space>
      )},
  ];

  return (
    <div>
      <Space style={{ marginBottom: 16 }}>
        <Title level={4} style={{ margin: 0, marginRight: 16 }}>Agent 管理</Title>
        <Button type="primary" icon={<PlusOutlined />} onClick={handleRegister}>注册Agent</Button>
        <Button icon={<ReloadOutlined />} onClick={fetchData}>刷新</Button>
      </Space>
      <div style={{ marginBottom: 12, color: '#888' }}>
        在线: {agents.filter((a) => a.status === 'online').length} / 总数: {agents.length}
      </div>
      <Table dataSource={agents} columns={columns} rowKey="id" loading={loading} pagination={{ pageSize: 20 }} scroll={{ x: 1100 }} />

      {/* 注册新Agent */}
      <Modal title="注册新Agent" open={modalOpen} onCancel={() => setModalOpen(false)} onOk={handleSubmit} destroyOnClose>
        <Form form={form} layout="vertical" style={{ marginTop: 16 }}>
          <Form.Item name="org_id" label="所属工厂" rules={[{ required: true, message: '请选择工厂' }]}>
            <Select placeholder="选择工厂" options={orgs.map((o) => ({ value: o.id, label: o.name }))} />
          </Form.Item>
          <Form.Item name="agent_key" label="Agent Key (留空自动生成)" help={<span>此 Key 需要在 Agent 的 <code>agent_config.json</code> 中配置</span>}>
            <Input placeholder="自动生成" />
          </Form.Item>
          <Form.Item name="hostname" label="主机名"
            rules={[{ required: true, message: '请输入主机名' }]}>
            <Input placeholder="Agent 所在主机名（必填）" />
          </Form.Item>
          <Form.Item name="ip_address" label="IP地址"
            rules={[{ required: true, message: '请输入 IP 地址' }]}>
            <Input placeholder="Agent 所在 IP（必填）" />
          </Form.Item>
        </Form>
      </Modal>

      {/* 编辑Agent信息 */}
      <Modal title="编辑 Agent 信息" open={editModalOpen} onCancel={() => setEditModalOpen(false)} onOk={handleEditSubmit} destroyOnClose>
        <Form form={editForm} layout="vertical" style={{ marginTop: 16 }}>
          <Form.Item name="org_id" label="所属工厂">
            <Select placeholder="选择工厂" options={orgs.map((o) => ({ value: o.id, label: o.name }))} />
          </Form.Item>
          <Form.Item name="hostname" label="主机名"
            rules={[{ required: true, message: '请输入主机名' }]}>
            <Input placeholder="Agent 所在主机名（必填）" />
          </Form.Item>
          <Form.Item name="ip_address" label="IP地址"
            rules={[{ required: true, message: '请输入 IP 地址' }]}>
            <Input placeholder="Agent 所在 IP（必填）" />
          </Form.Item>
        </Form>
      </Modal>
    </div>
  );
}
