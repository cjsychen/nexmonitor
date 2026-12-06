import React, { useState, useEffect } from 'react';
import {
  Table, Tag, Space, Button, Select, Row, Col, Statistic, Card, message, Modal,
  Tabs, Form, Input, InputNumber, Switch, Typography, Popconfirm, DatePicker
} from 'antd';
import dayjs from 'dayjs';
import {
  CheckCircleOutlined, CloseCircleOutlined, ReloadOutlined,
  PlusOutlined, EditOutlined, DeleteOutlined
} from '@ant-design/icons';
import axios from 'axios';
import { formatTime } from '../utils/formatTime';

const { Title } = Typography;

// ========== 共享配置 ==========
const severityConfig = {
  critical: { color: '#ff4d4f', text: '严重' },
  warning: { color: '#faad14', text: '警告' },
  info: { color: '#1677ff', text: '提示' },
};
const statusConfig = {
  triggered: { color: '#ff4d4f', text: '已触发' },
  acknowledged: { color: '#faad14', text: '已确认' },
  resolved: { color: '#52c41a', text: '已恢复' },
};

// ========== 规则页专用 ==========
const metricOptions = [
  { value: 'cpu_percent', label: 'CPU 使用率 (%)' },
  { value: 'mem_percent', label: '内存使用率 (%)' },
  { value: 'disk_percent', label: '磁盘使用率 (%)' },
  { value: 'ping_avg_ms', label: 'Ping 平均延迟 (ms)' },
  { value: 'ping_loss_pct', label: 'Ping 丢包率 (%)' },
  { value: 'net_in_mbps', label: '网络入流量 (Mbps)' },
  { value: 'net_out_mbps', label: '网络出流量 (Mbps)' },
  { value: 'http_response_ms', label: 'HTTP 响应时间 (ms)' },
  { value: 'http_status_code', label: 'HTTP 状态码' },
  { value: 'port_open', label: '端口开放状态' },
  { value: 'service_status', label: '服务运行状态' },
  { value: 'process_status', label: '进程运行状态' },
  { value: 'snmp_cpu_percent', label: 'SNMP CPU 使用率 (%)' },
  { value: 'snmp_mem_percent', label: 'SNMP 内存使用率 (%)' },
];

const operatorOptions = [
  { value: '>', label: '>' },
  { value: '<', label: '<' },
  { value: '>=', label: '>=' },
  { value: '<=', label: '<=' },
  { value: '==', label: '==' },
  { value: '!=', label: '!=' },
];

// ========== 告警事件 Tab ==========
function AlertEventsTab() {
  const [events, setEvents] = useState([]);
  const [stats, setStats] = useState({});
  const [loading, setLoading] = useState(false);
  const [filterStatus, setFilterStatus] = useState('triggered');
  const [filterSeverity, setFilterSeverity] = useState(null);
  const [testing, setTesting] = useState(false);

  let role = null;
  try {
    role = JSON.parse(atob(localStorage.getItem('nexmonitor_token').split('.')[1])).role;
  } catch (e) {
    role = null;
  }

  const fetchEvents = async () => {
    setLoading(true);
    try {
      const params = {};
      if (filterStatus) params.status = filterStatus;
      if (filterSeverity) params.severity = filterSeverity;
      const [eventsRes, statsRes] = await Promise.all([
        axios.get('/api/v1/alerts/events', { params }),
        axios.get('/api/v1/alerts/stats'),
      ]);
      setEvents(eventsRes.data.items || []);
      setStats(statsRes.data);
    } catch (e) {
      message.error('获取告警数据失败');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchEvents();
    const t = setInterval(fetchEvents, 10000);
    return () => clearInterval(t);
  }, [filterStatus, filterSeverity]);

  // 实时事件到达后局部刷新（保留 10s 轮询兜底）
  useEffect(() => {
    const handler = () => fetchEvents();
    window.addEventListener('nexmonitor:alert', handler);
    window.addEventListener('nexmonitor:asset-status', handler);
    return () => {
      window.removeEventListener('nexmonitor:alert', handler);
      window.removeEventListener('nexmonitor:asset-status', handler);
    };
  }, [filterStatus, filterSeverity]);

  const handleTestNotify = async () => {
    setTesting(true);
    try {
      await axios.post('/api/v1/alerts/notifications/test', {});
      message.success('测试邮件已发送，请检查收件箱');
    } catch (e) {
      message.error(e.response?.data?.error || '测试邮件发送失败');
    } finally {
      setTesting(false);
    }
  };

  const handleAcknowledge = async (id) => {
    try {
      await axios.post(`/api/v1/alerts/events/${id}/acknowledge`);
      message.success('已确认');
      fetchEvents();
    } catch (e) {}
  };

  const handleResolve = async (id) => {
    try {
      await axios.post(`/api/v1/alerts/events/${id}/resolve`);
      message.success('已关闭');
      fetchEvents();
    } catch (e) {}
  };

  const eventColumns = [
    { title: '等级', dataIndex: 'severity', key: 'severity', width: 80,
      render: (v) => {
        const c = severityConfig[v];
        return c ? <Tag color={c.color}>{c.text}</Tag> : v;
      } },
    { title: '标题', dataIndex: 'title', key: 'title', width: 280 },
    { title: '设备', key: 'asset', width: 180,
      render: (_, r) => `${r.asset_name || '-'} (${r.asset_ip || ''})` },
    { title: '指标', key: 'metric', width: 160,
      render: (_, r) => `${r.metric_name}: ${r.metric_value !== null ? r.metric_value : '-'}` },
    { title: '阈值', dataIndex: 'threshold_value', key: 'threshold', width: 80 },
    { title: '状态', dataIndex: 'status', key: 'status', width: 110,
      render: (v, r) => {
        const c = statusConfig[v];
        return (
          <Space size={4}>
            {c ? <Tag color={c.color}>{c.text}</Tag> : v}
            {r.suppressed && <Tag>静默</Tag>}
            {r.flap_count > 0 && <Tag color="orange">抖动 {r.flap_count} 次</Tag>}
          </Space>
        );
      } },
    { title: '触发时间', dataIndex: 'triggered_at', key: 'time', width: 170,
      render: (v) => formatTime(v) },
    { title: '恢复时间', dataIndex: 'resolved_at', key: 'resolved_time', width: 170,
      render: (v) => v ? formatTime(v) : '-' },
    { title: '操作', key: 'actions', width: 120, fixed: 'right',
      render: (_, r) => (
        <Space>
          {r.status === 'triggered' && <Button size="small" type="link" onClick={() => handleAcknowledge(r.id)}>确认</Button>}
          {(r.status === 'triggered' || r.status === 'acknowledged') && <Button size="small" type="link" danger onClick={() => handleResolve(r.id)}>关闭</Button>}
        </Space>
      )},
  ];

  return (
    <div>
      <Row gutter={16} style={{ marginBottom: 16 }}>
        <Col span={4}><Card><Statistic title="今日待处理" value={stats.today_pending || 0} valueStyle={{ color: '#ff4d4f' }} /></Card></Col>
        <Col span={4}><Card><Statistic title="已触发" value={stats.triggered || 0} valueStyle={{ color: '#ff4d4f' }} /></Card></Col>
        <Col span={4}><Card><Statistic title="已确认" value={stats.acknowledged || 0} valueStyle={{ color: '#faad14' }} /></Card></Col>
        {stats.by_severity && Object.entries(stats.by_severity).map(([k, v]) => (
          <Col span={4} key={k}><Card><Statistic title={severityConfig[k]?.text || k} value={v} valueStyle={{ color: severityConfig[k]?.color }} /></Card></Col>
        ))}
      </Row>
      <Space style={{ marginBottom: 16 }}>
        <Select value={filterStatus} onChange={setFilterStatus} style={{ width: 120 }}
          options={[
            { value: 'triggered', label: '已触发' },
            { value: 'acknowledged', label: '已确认' },
            { value: 'resolved', label: '已恢复' },
          ]} />
        <Select value={filterSeverity} onChange={setFilterSeverity} style={{ width: 120 }} allowClear placeholder="等级"
          options={[
            { value: 'critical', label: '严重' },
            { value: 'warning', label: '警告' },
            { value: 'info', label: '提示' },
          ]} />
        <Button icon={<ReloadOutlined />} onClick={fetchEvents}>刷新</Button>
        {role === 'admin' && (
          <Button loading={testing} onClick={handleTestNotify}>测试邮件通知</Button>
        )}
      </Space>
      <Table dataSource={events} columns={eventColumns} rowKey="id" loading={loading} scroll={{ x: 1200 }} pagination={{ pageSize: 20 }} />
    </div>
  );
}

// ========== 告警规则 Tab ==========
function AlertRulesTab() {
  const [rules, setRules] = useState([]);
  const [assets, setAssets] = useState([]);
  const [loading, setLoading] = useState(false);
  const [modalOpen, setModalOpen] = useState(false);
  const [editingRule, setEditingRule] = useState(null);
  const [form] = Form.useForm();

  const fetchRules = async () => {
    setLoading(true);
    try {
      const [rulesRes, assetsRes] = await Promise.all([
        axios.get('/api/v1/alerts/rules'),
        axios.get('/api/v1/assets/', { params: { page_size: 200 } }),
      ]);
      setRules(rulesRes.data || []);
      setAssets(assetsRes.data.items || []);
    } catch (e) {
      message.error('获取数据失败');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { fetchRules(); }, []);

  const handleCreate = () => {
    setEditingRule(null);
    form.resetFields();
    form.setFieldsValue({ enabled: true, severity: 'warning', duration_seconds: 60, recovery_margin: 0, recovery_count: 1 });
    setModalOpen(true);
  };

  const handleEdit = (record) => {
    setEditingRule(record);
    form.setFieldsValue({
      ...record,
      threshold: record.threshold != null ? String(record.threshold) : '',
    });
    setModalOpen(true);
  };

  const handleDelete = async (id) => {
    try {
      await axios.delete(`/api/v1/alerts/rules/${id}`);
      message.success('已删除');
      fetchRules();
    } catch (e) {
      message.error('删除失败');
    }
  };

  const handleSubmit = async () => {
    const values = await form.validateFields();
    const payload = { ...values, asset_id: values.asset_id || null };
    try {
      if (editingRule) {
        await axios.put(`/api/v1/alerts/rules/${editingRule.id}`, payload);
        message.success('更新成功');
      } else {
        await axios.post('/api/v1/alerts/rules', payload);
        message.success('创建成功');
      }
      setModalOpen(false);
      fetchRules();
    } catch (e) {
      message.error(e.response?.data?.error || '操作失败');
    }
  };

  const ruleColumns = [
    { title: '关联资产', key: 'asset', width: 160,
      render: (_, r) => r.asset_name ? `${r.asset_name} (${r.asset_ip || ''})` : <Tag>全局</Tag> },
    { title: '监控指标', dataIndex: 'metric_name', key: 'metric', width: 150,
      render: (v) => {
        const m = metricOptions.find((o) => o.value === v);
        return m ? m.label : v;
      } },
    { title: '条件', key: 'condition', width: 130,
      render: (_, r) => <span><strong>{r.operator}</strong> {r.threshold}</span> },
    { title: '严重等级', dataIndex: 'severity', key: 'severity', width: 90,
      render: (v) => {
        const c = severityConfig[v];
        return c ? <Tag color={c.color}>{c.text}</Tag> : v;
      } },
    { title: '持续(s)', dataIndex: 'duration_seconds', key: 'duration', width: 80 },
    { title: '恢复条件', key: 'recovery', width: 140,
      render: (_, r) => `余量 ${r.recovery_margin ?? 0} / 连续 ${r.recovery_count ?? 1} 次` },
    { title: '消息模板', dataIndex: 'message_template', key: 'template', width: 200,
      render: (v) => v || '-', ellipsis: true },
    { title: '启用', dataIndex: 'enabled', key: 'enabled', width: 60,
      render: (v) => <Tag color={v ? 'green' : 'default'}>{v ? '开' : '关'}</Tag> },
    { title: '操作', key: 'actions', width: 120, fixed: 'right',
      render: (_, record) => (
        <Space>
          <Button type="link" size="small" icon={<EditOutlined />} onClick={() => handleEdit(record)} />
          <Popconfirm title="确认删除此规则?" onConfirm={() => handleDelete(record.id)}>
            <Button type="link" size="small" danger icon={<DeleteOutlined />} />
          </Popconfirm>
        </Space>
      )},
  ];

  return (
    <div>
      <Space style={{ marginBottom: 16 }}>
        <Button type="primary" icon={<PlusOutlined />} onClick={handleCreate}>新建规则</Button>
        <Button icon={<ReloadOutlined />} onClick={fetchRules}>刷新</Button>
      </Space>

      <Table
        dataSource={rules}
        columns={ruleColumns}
        rowKey="id"
        loading={loading}
        scroll={{ x: 1100 }}
        pagination={{ pageSize: 20 }}
        locale={{ emptyText: '暂无告警规则，点击"新建规则"添加' }}
      />

      <Modal
        title={editingRule ? '编辑告警规则' : '新建告警规则'}
        open={modalOpen}
        onCancel={() => setModalOpen(false)}
        onOk={handleSubmit}
        width={600}
        destroyOnClose
      >
        <Form form={form} layout="vertical" style={{ marginTop: 16 }}>
          <Row gutter={16}>
            <Col span={12}>
              <Form.Item name="asset_id" label="关联资产" help="不选则为全局规则，对所有资产生效">
                <Select
                  placeholder="选择资产（留空=全局）"
                  allowClear
                  showSearch
                  filterOption={(input, option) => (option?.label ?? '').toLowerCase().includes(input.toLowerCase())}
                  options={assets.map((a) => ({ value: a.id, label: `${a.name} (${a.ip_address})` }))}
                />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="metric_name" label="监控指标" rules={[{ required: true, message: '请选择监控指标' }]}>
                <Select placeholder="选择指标" options={metricOptions} />
              </Form.Item>
            </Col>
          </Row>
          <Row gutter={16}>
            <Col span={8}>
              <Form.Item name="operator" label="比较运算符" rules={[{ required: true, message: '请选择运算符' }]}>
                <Select options={operatorOptions} />
              </Form.Item>
            </Col>
            <Col span={8}>
              <Form.Item
                name="threshold"
                label="阈值"
                rules={[{ required: true, message: '请输入阈值' }]}
                getValueProps={(v) => ({ value: v != null ? String(v) : '' })}
                getValueFromEvent={(e) => e.target.value}
              >
                <Input placeholder="数值或字符串" />
              </Form.Item>
            </Col>
            <Col span={8}>
              <Form.Item name="severity" label="严重等级" rules={[{ required: true }]}>
                <Select options={[
                  { value: 'critical', label: '🔴 严重' },
                  { value: 'warning', label: '🟡 警告' },
                  { value: 'info', label: '🔵 提示' },
                ]} />
              </Form.Item>
            </Col>
          </Row>
          <Row gutter={16}>
            <Col span={8}>
              <Form.Item name="duration_seconds" label="持续时长(秒)" help="指标持续超标多久才触发告警">
                <InputNumber style={{ width: '100%' }} min={0} max={3600} placeholder="60" />
              </Form.Item>
            </Col>
            <Col span={8}>
              <Form.Item name="enabled" label="启用规则" valuePropName="checked">
                <Switch checkedChildren="开" unCheckedChildren="关" />
              </Form.Item>
            </Col>
          </Row>
          <Row gutter={16}>
            <Col span={12}>
              <Form.Item
                name="recovery_margin"
                label="恢复余量"
                help="指标需越过阈值该幅度才视为恢复（防临界抖动）"
              >
                <InputNumber style={{ width: '100%' }} min={0} step={0.1} placeholder="0" />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item
                name="recovery_count"
                label="连续正常次数"
                help="连续多少次正常采样后才自动关闭告警"
              >
                <InputNumber style={{ width: '100%' }} min={1} max={100} placeholder="1" />
              </Form.Item>
            </Col>
          </Row>
          <Form.Item name="message_template" label="告警消息模板" help="可用变量: {asset_name}, {metric_name}, {metric_value}, {threshold}">
            <Input placeholder="如: {asset_name} 的 {metric_name} 达到 {metric_value}，超过阈值 {threshold}" />
          </Form.Item>
        </Form>
      </Modal>
    </div>
  );
}

// ========== 维护窗口 Tab ==========
function MaintenanceTab() {
  const [windows, setWindows] = useState([]);
  const [assets, setAssets] = useState([]);
  const [orgs, setOrgs] = useState([]);
  const [loading, setLoading] = useState(false);
  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState(null);
  const [form] = Form.useForm();
  const scopeType = Form.useWatch('scope_type', form);

  const fetchAll = async () => {
    setLoading(true);
    try {
      const [w, a, o] = await Promise.all([
        axios.get('/api/v1/alerts/maintenance'),
        axios.get('/api/v1/assets'),
        axios.get('/api/v1/assets/organizations'),
      ]);
      setWindows(w.data || []);
      setAssets(a.data || []);
      setOrgs(o.data || []);
    } catch (e) {
      message.error('获取维护窗口失败');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { fetchAll(); }, []);

  const openCreate = () => {
    setEditing(null);
    form.resetFields();
    form.setFieldsValue({ scope_type: 'global', enabled: true });
    setModalOpen(true);
  };

  const openEdit = (record) => {
    setEditing(record);
    form.setFieldsValue({
      scope_type: record.scope_type,
      scope_id: record.scope_id,
      reason: record.reason,
      enabled: record.enabled,
      start_time: record.start_time ? dayjs(record.start_time) : null,
      end_time: record.end_time ? dayjs(record.end_time) : null,
    });
    setModalOpen(true);
  };

  const handleSubmit = async () => {
    const values = await form.validateFields();
    const payload = {
      scope_type: values.scope_type,
      scope_id: values.scope_type === 'global' ? null : values.scope_id,
      reason: values.reason || '',
      enabled: values.enabled,
      start_time: values.start_time?.toISOString(),
      end_time: values.end_time?.toISOString(),
    };
    try {
      if (editing) {
        await axios.put(`/api/v1/alerts/maintenance/${editing.id}`, payload);
        message.success('更新成功');
      } else {
        await axios.post('/api/v1/alerts/maintenance', payload);
        message.success('创建成功');
      }
      setModalOpen(false);
      fetchAll();
    } catch (e) {
      message.error(e.response?.data?.error || '操作失败');
    }
  };

  const handleDelete = async (id) => {
    try {
      await axios.delete(`/api/v1/alerts/maintenance/${id}`);
      message.success('已删除');
      fetchAll();
    } catch (e) {
      message.error('删除失败');
    }
  };

  const columns = [
    { title: '范围', key: 'scope', width: 200,
      render: (_, r) => `${r.scope_type === 'global' ? '全局' : (r.scope_type === 'org' ? '组织' : '资产')} / ${r.scope_name}` },
    { title: '开始时间', dataIndex: 'start_time', key: 'start', width: 170, render: (v) => formatTime(v) },
    { title: '结束时间', dataIndex: 'end_time', key: 'end', width: 170, render: (v) => formatTime(v) },
    { title: '原因', dataIndex: 'reason', key: 'reason', ellipsis: true },
    { title: '创建人', dataIndex: 'created_by', key: 'creator', width: 100 },
    { title: '启用', dataIndex: 'enabled', key: 'enabled', width: 70,
      render: (v) => <Tag color={v ? 'green' : 'default'}>{v ? '开' : '关'}</Tag> },
    { title: '操作', key: 'actions', width: 140,
      render: (_, r) => (
        <Space>
          <Button size="small" type="link" icon={<EditOutlined />} onClick={() => openEdit(r)}>编辑</Button>
          <Popconfirm title="确认删除？" onConfirm={() => handleDelete(r.id)}>
            <Button size="small" type="link" danger icon={<DeleteOutlined />}>删除</Button>
          </Popconfirm>
        </Space>
      ) },
  ];

  return (
    <div>
      <Space style={{ marginBottom: 16 }}>
        <Button type="primary" icon={<PlusOutlined />} onClick={openCreate}>新建维护窗口</Button>
        <Button icon={<ReloadOutlined />} onClick={fetchAll}>刷新</Button>
      </Space>
      <Table rowKey="id" columns={columns} dataSource={windows} loading={loading}
        scroll={{ x: 1000 }} pagination={false} />
      <Modal
        title={editing ? '编辑维护窗口' : '新建维护窗口'}
        open={modalOpen}
        onCancel={() => setModalOpen(false)}
        onOk={handleSubmit}
        destroyOnClose
        width={560}
      >
        <Form form={form} layout="vertical" style={{ marginTop: 16 }}>
          <Form.Item name="scope_type" label="生效范围" rules={[{ required: true }]}>
            <Select
              onChange={() => form.setFieldValue('scope_id', undefined)}
              options={[
                { value: 'global', label: '全局（所有资产）' },
                { value: 'org', label: '指定组织' },
                { value: 'asset', label: '指定资产' },
              ]}
            />
          </Form.Item>
          {scopeType === 'asset' && (
            <Form.Item name="scope_id" label="选择资产" rules={[{ required: true, message: '请选择资产' }]}>
              <Select showSearch optionFilterProp="label"
                options={assets.map((a) => ({ value: a.id, label: `${a.name} (${a.ip_address})` }))} />
            </Form.Item>
          )}
          {scopeType === 'org' && (
            <Form.Item name="scope_id" label="选择组织" rules={[{ required: true, message: '请选择组织' }]}>
              <Select showSearch optionFilterProp="label"
                options={orgs.map((o) => ({ value: o.id, label: o.name }))} />
            </Form.Item>
          )}
          <Row gutter={16}>
            <Col span={12}>
              <Form.Item name="start_time" label="开始时间" rules={[{ required: true, message: '请选择开始时间' }]}>
                <DatePicker showTime style={{ width: '100%' }} />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="end_time" label="结束时间" rules={[{ required: true, message: '请选择结束时间' }]}>
                <DatePicker showTime style={{ width: '100%' }} />
              </Form.Item>
            </Col>
          </Row>
          <Form.Item name="reason" label="原因说明">
            <Input placeholder="如：设备升级维护" />
          </Form.Item>
          <Form.Item name="enabled" label="启用窗口" valuePropName="checked">
            <Switch checkedChildren="开" unCheckedChildren="关" />
          </Form.Item>
        </Form>
      </Modal>
    </div>
  );
}

// ========== 告警中心主页面 (Tab 整合) ==========
export default function AlertCenter() {
  const tabItems = [
    { key: 'events', label: '告警事件', children: <AlertEventsTab /> },
    { key: 'rules', label: '告警规则', children: <AlertRulesTab /> },
    { key: 'maintenance', label: '维护窗口', children: <MaintenanceTab /> },
  ];

  return (
    <div>
      <Title level={4} style={{ marginBottom: 24 }}>告警中心</Title>
      <Tabs defaultActiveKey="events" items={tabItems} />
    </div>
  );
}
