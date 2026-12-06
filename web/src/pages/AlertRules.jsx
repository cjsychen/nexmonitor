import React, { useState, useEffect } from 'react';
import { Table, Button, Modal, Form, Input, InputNumber, Select, Switch, Space, Tag, message, Row, Col, Typography, Popconfirm } from 'antd';
import { PlusOutlined, ReloadOutlined, EditOutlined, DeleteOutlined } from '@ant-design/icons';
import axios from 'axios';

const { Title } = Typography;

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

const severityConfig = {
  critical: { color: '#ff4d4f', text: '严重' },
  warning: { color: '#faad14', text: '警告' },
  info: { color: '#1677ff', text: '提示' },
};

// 自定义 Input，强制所有值为字符串，防止 Antd Form 将数字字段的值自动转 number 导致字符串被清空
const StringInput = ({ value, onChange, ...rest }) => {
  const displayValue = value === undefined || value === null ? '' : String(value);
  const handleChange = (e) => {
    const rawValue = e.target.value;
    // 空字符串按空字符串提交，不做类型转换
    onChange(rawValue);
  };
  return <Input {...rest} value={displayValue} onChange={handleChange} />;
};

export default function AlertRules() {
  const [rules, setRules] = useState([]);
  const [assets, setAssets] = useState([]);
  const [loading, setLoading] = useState(false);
  const [modalOpen, setModalOpen] = useState(false);
  const [editingRule, setEditingRule] = useState(null);
  const [form] = Form.useForm();

  // 阈值统一用文本输入框，字符串类型填 stopped/closed，数值类型填数字，后端自动转换

  const fetchData = async () => {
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

  useEffect(() => { fetchData(); }, []);

  const handleCreate = () => {
    setEditingRule(null);
    form.resetFields();
    form.setFieldsValue({ enabled: true, severity: 'warning', duration_seconds: 60 });
    setModalOpen(true);
  };

  const handleEdit = (record) => {
    setEditingRule(record);
    form.setFieldsValue(record);
    setModalOpen(true);
  };

  const handleDelete = async (id) => {
    try {
      await axios.delete(`/api/v1/alerts/rules/${id}`);
      message.success('已删除');
      fetchData();
    } catch (e) {
      message.error('删除失败');
    }
  };

  const handleSubmit = async () => {
    const values = await form.validateFields();
    // 未选资产时 asset_id 置为 null（全局规则）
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
      fetchData();
    } catch (e) {
      message.error(e.response?.data?.error || '操作失败');
    }
  };

  const columns = [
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
        <Title level={4} style={{ margin: 0, marginRight: 16 }}>告警规则管理</Title>
        <Button type="primary" icon={<PlusOutlined />} onClick={handleCreate}>新建规则</Button>
        <Button icon={<ReloadOutlined />} onClick={fetchData}>刷新</Button>
      </Space>

      <Table
        dataSource={rules}
        columns={columns}
        rowKey="id"
        loading={loading}
        scroll={{ x: 1100 }}
        pagination={{ pageSize: 20 }}
        locale={{ emptyText: '暂无告警规则，点击"新建规则"添加' }}
      />

      <Modal
        title={editingRule ? '编辑告警规则' : '新建告警规则'}
        open={modalOpen}
        onCancel={() => { form.resetFields(); setModalOpen(false); }}
        onOk={handleSubmit}
        width={600}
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
              >
                <StringInput placeholder="数值或字符串" />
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
          <Form.Item name="message_template" label="告警消息模板" help="可用变量: {asset_name}, {metric_name}, {metric_value}, {threshold}">
            <Input placeholder="如: {asset_name} 的 {metric_name} 达到 {metric_value}，超过阈值 {threshold}" />
          </Form.Item>
        </Form>
      </Modal>
    </div>
  );
}
