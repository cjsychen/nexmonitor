import React, { useState, useEffect } from 'react';
import { Table, Button, Modal, Form, Input, Select, Space, Tag, message, Row, Col, Tree, Switch, Tooltip } from 'antd';
import { PlusOutlined, ReloadOutlined, EditOutlined, DeleteOutlined, QuestionCircleOutlined, SettingOutlined,
  ApartmentOutlined, HomeOutlined, BankOutlined, TeamOutlined, MinusCircleOutlined, DownloadOutlined } from '@ant-design/icons';
import { useNavigate } from 'react-router-dom';
import axios from 'axios';

const assetTypes = [
  { value: 'server', label: '服务器' },
  { value: 'desktop', label: '台式机' },
  { value: 'laptop', label: '笔记本' },
  { value: 'router', label: '路由器' },
  { value: 'switch', label: '交换机' },
  { value: 'firewall', label: '防火墙' },
  { value: 'vpn_host', label: 'VPN设备' },
  { value: 'printer', label: '打印机' },
  { value: 'storage', label: '存储' },
  { value: 'ups', label: 'UPS' },
  { value: 'pdu', label: 'PDU' },
  { value: 'patch_panel', label: '配线架' },
  { value: 'sensor', label: '传感器' },
  { value: 'other', label: '其他' },
];

const statusColors = {
  online: 'green', offline: 'red', unknown: 'default', maintenance: 'orange',
};

// 主机类资产（服务器/台式机/笔记本）共用本地采集与端点监控配置
const hostLikeTypes = ['server', 'desktop', 'laptop'];

const osOptions = [
  { value: 'Windows Server 2022', label: 'Windows Server 2022' },
  { value: 'Windows Server 2019', label: 'Windows Server 2019' },
  { value: 'Windows Server 2016', label: 'Windows Server 2016' },
  { value: 'Windows 10', label: 'Windows 10' },
  { value: 'Windows 11', label: 'Windows 11' },
  { value: 'CentOS 7', label: 'CentOS 7' },
  { value: 'CentOS 8', label: 'CentOS 8' },
  { value: 'Rocky Linux 8', label: 'Rocky Linux 8' },
  { value: 'Rocky Linux 9', label: 'Rocky Linux 9' },
  { value: 'Ubuntu 20.04', label: 'Ubuntu 20.04' },
  { value: 'Ubuntu 22.04', label: 'Ubuntu 22.04' },
  { value: 'Debian 11', label: 'Debian 11' },
  { value: 'Debian 12', label: 'Debian 12' },
  { value: 'Red Hat 8', label: 'Red Hat 8' },
  { value: 'Red Hat 9', label: 'Red Hat 9' },
  { value: 'Cisco IOS', label: 'Cisco IOS' },
  { value: 'Cisco NX-OS', label: 'Cisco NX-OS' },
  { value: 'Huawei VRP', label: 'Huawei VRP' },
  { value: 'H3C Comware', label: 'H3C Comware' },
  { value: 'VMware ESXi', label: 'VMware ESXi' },
  { value: 'macOS', label: 'macOS' },
  { value: '其他', label: '其他' },
];

const snmpVersions = [
  { value: 1, label: 'SNMP v1' },
  { value: 2, label: 'SNMP v2c' },
  { value: 3, label: 'SNMP v3' },
];

export default function Assets() {
  const [assets, setAssets] = useState([]);
  const [organizations, setOrganizations] = useState([]);
  const [agents, setAgents] = useState([]);
  const [loading, setLoading] = useState(false);
  const [modalOpen, setModalOpen] = useState(false);
  const [editingAsset, setEditingAsset] = useState(null);
  const [form] = Form.useForm();
  const [selectedOrg, setSelectedOrg] = useState(null);
  const navigate = useNavigate();

  const snmpEnabled = Form.useWatch('snmp_enabled', form);
  const wmiEnabled = Form.useWatch('wmi_enabled', form);
  const psutilEnabled = Form.useWatch('psutil_enabled', form);
  const httpEnabled = Form.useWatch('http_enabled', form);
  const tcpEnabled = Form.useWatch('tcp_enabled', form);
  const serviceEnabled = Form.useWatch('service_enabled', form);
  const processEnabled = Form.useWatch('process_enabled', form);
  const assetType = Form.useWatch('asset_type', form);
  const formOrgId = Form.useWatch('org_id', form);

  const fetchOrgs = async () => {
    try {
      const resp = await axios.get('/api/v1/assets/organizations');
      setOrganizations(resp.data);
    } catch (e) {}
  };

  const fetchAgents = async () => {
    try {
      const resp = await axios.get('/api/v1/agents/');
      setAgents(resp.data || []);
    } catch (e) {}
  };

  const fetchAssets = async () => {
    setLoading(true);
    try {
      const params = selectedOrg ? { org_id: selectedOrg } : {};
      const resp = await axios.get('/api/v1/assets/', { params });
      setAssets(resp.data.items || []);
    } catch (e) {
      message.error('获取资产列表失败');
    } finally {
      setLoading(false);
    }
  };

  const handleExport = async () => {
    try {
      const params = selectedOrg ? { org_id: selectedOrg } : {};
      const resp = await axios.get('/api/v1/assets/export', {
        params,
        responseType: 'blob',
      });
      const url = window.URL.createObjectURL(new Blob([resp.data]));
      const link = document.createElement('a');
      const disposition = resp.headers['content-disposition'];
      let filename = '资产列表.xlsx';
      if (disposition) {
        const match = disposition.match(/filename[^;=\n]*=((['"]).*?\2|[^;\n]*)/);
        if (match) filename = match[1].replace(/['"]/g, '');
      }
      link.href = url;
      link.download = filename;
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
      window.URL.revokeObjectURL(url);
      message.success('导出成功');
    } catch (e) {
      message.error('导出失败');
    }
  };

  useEffect(() => { fetchOrgs(); fetchAgents(); }, []);
  useEffect(() => { fetchAssets(); }, [selectedOrg]);

  const normalizeHttpEndpoints = (record) => {
    const extra = record.extra_config || {};
    if (extra.http_endpoints && extra.http_endpoints.length > 0) {
      return extra.http_endpoints.map(ep => ({
        url: ep.url || '',
        method: ep.method || 'GET',
        timeout: ep.timeout || 10,
      }));
    }
    if (record.http_url) {
      return [{ url: record.http_url, method: record.http_method || 'GET', timeout: record.http_timeout || 10 }];
    }
    return [{ url: '', method: 'GET', timeout: 10 }];
  };

  const normalizeTcpPorts = (record) => {
    const extra = record.extra_config || {};
    if (extra.tcp_ports && extra.tcp_ports.length > 0) {
      return extra.tcp_ports.map(p => typeof p === 'object' ? p : { port: p });
    }
    return [{ port: '' }];
  };

  const normalizeServiceNames = (record) => {
    const extra = record.extra_config || {};
    if (extra.service_names && extra.service_names.length > 0) {
      return extra.service_names.map(s => ({ name: s }));
    }
    return [{ name: '' }];
  };

  const normalizeProcessNames = (record) => {
    const extra = record.extra_config || {};
    if (extra.process_names && extra.process_names.length > 0) {
      return extra.process_names.map(p => ({ name: p }));
    }
    return [{ name: '' }];
  };

  const handleCreate = () => {
    setEditingAsset(null);
    form.resetFields();
    setModalOpen(true);
  };

  const handleEdit = (record) => {
    setEditingAsset(record);
    const extra = record.extra_config || {};
    const hasTcpPorts = extra.tcp_ports && extra.tcp_ports.length > 0;
    form.setFieldsValue({
      ...record,
      assigned_agent_id: record.assigned_agent_id || undefined,
      snmp_enabled: record.snmp_enabled || false,
      wmi_enabled: record.wmi_enabled || false,
      psutil_enabled: record.psutil_enabled || false,
      http_enabled: record.http_enabled || false,
      http_endpoints: normalizeHttpEndpoints(record),
      tcp_enabled: hasTcpPorts,
      tcp_ports: normalizeTcpPorts(record),
      service_enabled: !!(extra.service_names && extra.service_names.length > 0),
      service_names: normalizeServiceNames(record),
      process_enabled: !!(extra.process_names && extra.process_names.length > 0),
      process_names: normalizeProcessNames(record),
    });
    setModalOpen(true);
  };

  const handleDelete = async (id) => {
    Modal.confirm({
      title: '确认删除',
      content: '删除后不可恢复，是否继续？',
      onOk: async () => {
        await axios.delete(`/api/v1/assets/${id}`);
        message.success('已删除');
        fetchAssets();
      },
    });
  };

  const handleSubmit = async () => {
    const values = await form.validateFields();
    try {
      // 编辑时确保 assigned_agent_id 被显式传递（允许清空分配）
      const payload = { ...values, assigned_agent_id: values.assigned_agent_id ?? null };
      // 将 http_endpoints 序列化到 extra_config
      const endpoints = values.http_endpoints?.filter(ep => ep.url?.trim()) || [];
      payload.extra_config = { ...(payload.extra_config || {}), http_endpoints: endpoints };
      // 将 tcp_ports 序列化到 extra_config
      if (values.tcp_enabled) {
        const tcpPorts = values.tcp_ports?.filter(p => p.port && String(p.port).trim()) || [];
        payload.extra_config.tcp_ports = tcpPorts.map(p => parseInt(p.port, 10)).filter(p => !isNaN(p) && p > 0 && p < 65536);
      } else {
        delete payload.extra_config.tcp_ports;
      }
      // 服务运行状态
      if (values.service_enabled) {
        const serviceNames = values.service_names?.filter(s => s.name && s.name.trim()) || [];
        payload.extra_config.service_names = serviceNames.map(s => s.name.trim());
      } else {
        delete payload.extra_config.service_names;
      }
      // 进程运行状态
      if (values.process_enabled) {
        const processNames = values.process_names?.filter(p => p.name && p.name.trim()) || [];
        payload.extra_config.process_names = processNames.map(p => p.name.trim());
      } else {
        delete payload.extra_config.process_names;
      }
      if (endpoints.length > 0) {
        payload.http_url = endpoints[0].url;
        payload.http_method = endpoints[0].method;
        payload.http_timeout = endpoints[0].timeout;
      }
      if (editingAsset) {
        await axios.put(`/api/v1/assets/${editingAsset.id}`, payload);
        message.success('更新成功');
      } else {
        await axios.post('/api/v1/assets/', payload);
        message.success('创建成功');
      }
      setModalOpen(false);
      fetchAssets();
    } catch (e) {
      message.error(e.response?.data?.error || '操作失败');
    }
  };

  const orgTypeIcons = {
  group: <HomeOutlined />,
  factory: <BankOutlined />,
  department: <TeamOutlined />,
};

const orgTypeLabels = {
  group: '集团',
  factory: '工厂',
  department: '部门',
};

const orgTypeColors = {
  group: 'red',
  factory: 'blue',
  department: 'green',
};

const orgTreeData = (orgs, parentId = null) => {
  return orgs
    .filter((o) => o.parent_id === parentId)
    .sort((a, b) => a.id - b.id)
    .map((o) => ({
      key: o.id,
      title: (
        <Space>
          <span style={{ color: '#666' }}>{orgTypeIcons[o.org_type] || <ApartmentOutlined />}</span>
          <Tag color={orgTypeColors[o.org_type] || 'default'} style={{ margin: 0 }}>
            {orgTypeLabels[o.org_type] || o.org_type}
          </Tag>
          <span>{o.name}</span>
          {o.status === 'disabled' && <Tag color="red" style={{ margin: 0, fontSize: 11 }}>已停用</Tag>}
        </Space>
      ),
      children: orgTreeData(orgs, o.id),
    }));
};

  const columns = [
    { title: '名称', dataIndex: 'name', key: 'name', width: 180 },
    { title: 'IP地址', dataIndex: 'ip_address', key: 'ip', width: 140 },
    { title: '类型', dataIndex: 'asset_type', key: 'type', width: 90,
      render: (v) => {
        const t = assetTypes.find((at) => at.value === v);
        return t ? t.label : v;
      } },
    { title: '操作系统', dataIndex: 'os_name', key: 'os', width: 140,
      render: (v) => v || '-' },
    { title: '所属工厂', dataIndex: 'org_name', key: 'org', width: 150,
      render: (v, r) => {
        const org = organizations.find((o) => o.id === r.org_id);
        if (org?.status === 'disabled') {
          return (
            <Space size={4}>
              <span>{v}</span>
              <Tag color="red" style={{ margin: 0, fontSize: 11 }}>已停用</Tag>
            </Space>
          );
        }
        return v || '-';
      } },
    { title: '品牌/型号', key: 'brand', width: 150,
      render: (_, r) => `${r.brand || '-'} ${r.model || ''}` },
    { title: '位置', dataIndex: 'location', key: 'location', width: 110,
      render: (v) => v || '-' },
    { title: '机柜', key: 'rack', width: 150,
      render: (_, r) => {
        if (!r.rack_name) return '-';
        const height = r.rack_u_height || 1;
        const range = height > 1
          ? `U${r.rack_u_start}-U${r.rack_u_start + height - 1}`
          : `U${r.rack_u_start}`;
        return <Tag color="blue">{r.rack_name} {range}</Tag>;
      } },
    { title: '状态', dataIndex: 'status', key: 'status', width: 70,
      render: (v) => <Tag color={statusColors[v] || 'default'}>{v === 'online' ? '在线' : v === 'offline' ? '离线' : v === 'unknown' ? '未知' : v || '未知'}</Tag> },
    { title: '采集Agent', dataIndex: 'assigned_agent_id', key: 'agent', width: 130,
      render: (agentId) => {
        if (!agentId) return <Tag color="default">未分配</Tag>;
        const agent = agents.find((a) => a.id === agentId);
        return agent ? <Tag color="blue">{agent.hostname || agent.agent_key}</Tag> : '-';
      } },
    { title: '标签', dataIndex: 'tags', key: 'tags', width: 160,
      render: (tags) => tags?.length ? tags.map((t) => <Tag key={t} color="blue">{t}</Tag>) : '-' },
    { title: '操作', key: 'actions', width: 120, fixed: 'right',
      render: (_, record) => (
        <Space>
          <Button type="link" size="small" icon={<EditOutlined />} onClick={() => handleEdit(record)} />
          <Button type="link" size="small" danger icon={<DeleteOutlined />} onClick={() => handleDelete(record.id)} />
        </Space>
      )},
  ];

  return (
    <div>
      <Row gutter={24}>
        <Col span={6}>
          <div style={{ background: '#fff', padding: 16, borderRadius: 8, border: '1px solid #f0f0f0' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
              <span style={{ fontWeight: 500, color: '#333', fontSize: 14 }}>
                <ApartmentOutlined style={{ marginRight: 6 }} /> 组织架构
              </span>
              <Tooltip title="维护组织架构">
                <Button type="text" size="small" icon={<SettingOutlined />} onClick={() => navigate('/organizations')} />
              </Tooltip>
            </div>
            {orgTreeData(organizations).length > 0 ? (
              <Tree
                treeData={orgTreeData(organizations)}
                selectedKeys={selectedOrg ? [selectedOrg] : []}
                onSelect={(keys) => { if (keys.length > 0) setSelectedOrg(keys[0]); }}
                defaultExpandAll
                showLine={{ showLeafIcon: false }}
              />
            ) : <p style={{ color: '#999' }}>暂无组织数据</p>}
          </div>
        </Col>
        <Col span={18}>
          <Space style={{ marginBottom: 16 }}>
            <Button type="primary" icon={<PlusOutlined />} onClick={handleCreate}>添加资产</Button>
            <Button icon={<ReloadOutlined />} onClick={fetchAssets}>刷新</Button>
            <Button icon={<DownloadOutlined />} onClick={handleExport}>导出Excel</Button>
          </Space>
          <Table
            dataSource={assets}
            columns={columns}
            rowKey="id"
            loading={loading}
            scroll={{ x: 1400 }}
            pagination={{ pageSize: 20 }}
          />
        </Col>
      </Row>

      <Modal
        title={editingAsset ? '编辑资产' : '添加资产'}
        open={modalOpen}
        onCancel={() => setModalOpen(false)}
        onOk={handleSubmit}
        width={640}
        destroyOnClose
      >
        <Form form={form} layout="vertical" style={{ marginTop: 16 }}
          initialValues={{ snmp_enabled: false, wmi_enabled: false, psutil_enabled: false, snmp_version: 2, tcp_enabled: false, service_enabled: false, process_enabled: false }}>
          <Row gutter={16}>
            <Col span={8}>
              <Form.Item name="name" label="资产名称" rules={[{ required: true }]}>
                <Input placeholder="例如: 核心交换机-01" />
              </Form.Item>
            </Col>
            <Col span={8}>
              <Form.Item name="ip_address" label="IP地址" rules={[{ required: true }]}>
                <Input placeholder="192.168.1.1" />
              </Form.Item>
            </Col>
            <Col span={8}>
              <Form.Item name="mac_address" label="MAC地址">
                <Input placeholder="AA:BB:CC:DD:EE:FF" />
              </Form.Item>
            </Col>
          </Row>
          <Row gutter={16}>
            <Col span={8}>
              <Form.Item name="org_id" label="所属工厂" rules={[{ required: true }]}>
                <Select placeholder="选择工厂" options={organizations.map((o) => ({
                  value: o.id,
                  label: o.status === 'disabled' ? `${o.name}（已停用）` : o.name,
                }))} />
              </Form.Item>
            </Col>
            <Col span={8}>
              <Form.Item name="asset_type" label="设备类型" rules={[{ required: true }]}>
                <Select options={assetTypes} />
              </Form.Item>
            </Col>
            <Col span={8}>
              <Form.Item name="category" label="分类">
                <Select options={[
                  { value: 'physical', label: '物理设备' },
                  { value: 'virtual', label: '虚拟机' },
                  { value: 'network', label: '网络设备' },
                  { value: 'application', label: '应用服务' },
                ]} />
              </Form.Item>
            </Col>
          </Row>
          <Row gutter={16}>
            <Col span={8}><Form.Item name="brand" label="品牌"><Input placeholder="如 Cisco/HPE/Dell" /></Form.Item></Col>
            <Col span={8}><Form.Item name="model" label="型号"><Input placeholder="设备型号" /></Form.Item></Col>
            <Col span={8}>
              <Form.Item name="os_name" label="操作系统">
                <Select
                  showSearch
                  placeholder="选择或输入操作系统"
                  options={osOptions}
                  allowClear
                  filterOption={(input, option) => (option?.label ?? '').toLowerCase().includes(input.toLowerCase())}
                />
              </Form.Item>
            </Col>
          </Row>
          <Row gutter={16}>
            <Col span={12}>
              <Form.Item name="location" label="物理位置"><Input placeholder="如 A栋3楼机房" /></Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="tags" label="标签" help="输入标签后按回车添加">
                <Select mode="tags" placeholder="如: 生产环境, 核心设备" tokenSeparators={[',', '，']} />
              </Form.Item>
            </Col>
          </Row>
          <Row gutter={16}>
            <Col span={12}>
              <Form.Item name="assigned_agent_id" label="分配给采集Agent" help="不选则该资产不会被采集，选Agent则仅该Agent采集">
                <Select
                  allowClear
                  placeholder="选择Agent（可选）"
                  options={agents
                    .filter((a) => !formOrgId || a.org_id === formOrgId)
                    .map((a) => ({
                      value: a.id,
                      label: `${a.hostname || '未命名'} (${a.agent_key})`,
                    }))}
                />
              </Form.Item>
            </Col>
          </Row>

          {/* SNMP 配置 - 仅网络设备可见 */}
          {['router', 'switch', 'firewall', 'vpn_host'].includes(assetType) && (
          <div style={{ background: '#fafafa', padding: '12px 16px', borderRadius: 8, marginBottom: 16 }}>
            <Row gutter={16} align="middle">
              <Col>
                <Form.Item name="snmp_enabled" label="SNMP 采集" valuePropName="checked" style={{ marginBottom: 0 }}>
                  <Switch checkedChildren="开" unCheckedChildren="关" />
                </Form.Item>
              </Col>
              <Col>
                <Tooltip title="启用后可通过 SNMP 协议采集网络设备指标（如路由器、交换机）">
                  <QuestionCircleOutlined style={{ color: '#999' }} />
                </Tooltip>
              </Col>
            </Row>
            {snmpEnabled && (
              <Row gutter={16} style={{ marginTop: 12 }}>
                <Col span={8}>
                  <Form.Item name="snmp_version" label="SNMP 版本">
                    <Select options={snmpVersions} />
                  </Form.Item>
                </Col>
                <Col span={8}>
                  <Form.Item name="snmp_community" label="团体字 (Community)"
                    rules={snmpEnabled ? [{ required: true, message: '请输入SNMP团体字' }] : []}>
                    <Input placeholder="如: public" />
                  </Form.Item>
                </Col>
              </Row>
            )}
          </div>
          )}

          {/* WMI 配置 - 仅主机类资产可见 */}
          {hostLikeTypes.includes(assetType) && (
          <div style={{ background: '#fafafa', padding: '12px 16px', borderRadius: 8, marginBottom: 8 }}>
            <Row gutter={16} align="middle">
              <Col>
                <Form.Item name="wmi_enabled" label="WMI 远程管理" valuePropName="checked" style={{ marginBottom: 0 }}>
                  <Switch checkedChildren="开" unCheckedChildren="关" />
                </Form.Item>
              </Col>
              <Col>
                <Tooltip title="通过 WMI 远程采集 Windows 服务器的 CPU、内存、磁盘、服务等指标（需提供 Windows 凭据）">
                  <QuestionCircleOutlined style={{ color: '#999' }} />
                </Tooltip>
              </Col>
            </Row>
            {wmiEnabled && (
              <Row gutter={16} style={{ marginTop: 12 }}>
                <Col span={8}>
                  <Form.Item name="wmi_username" label="Windows 用户名"
                    rules={wmiEnabled ? [{ required: true, message: '请输入Windows用户名' }] : []}>
                    <Input placeholder="如: administrator" />
                  </Form.Item>
                </Col>
                <Col span={8}>
                  <Form.Item name="wmi_password" label="Windows 密码"
                    rules={wmiEnabled ? [{ required: true, message: '请输入Windows密码' }] : []}>
                    <Input.Password placeholder="Windows 登录密码" />
                  </Form.Item>
                </Col>
              </Row>
            )}
          </div>
          )}

          {/* psutil 本地采集 - 仅主机类资产可见 */}
          {hostLikeTypes.includes(assetType) && (
          <div style={{ background: '#fafafa', padding: '12px 16px', borderRadius: 8, marginBottom: 8 }}>
            <Row gutter={16} align="middle">
              <Col>
                <Form.Item name="psutil_enabled" label="psutil 本地采集" valuePropName="checked" style={{ marginBottom: 0 }}>
                  <Switch checkedChildren="开" unCheckedChildren="关" />
                </Form.Item>
              </Col>
              <Col>
                <span style={{ color: '#faad14', fontSize: 12 }}>⚠ 仅适用于分配给Agent本机资产</span>
                <Tooltip title="仅当资产 IP 与某个已注册 Agent 的 IP 一致时才能启用。Agent 通过 psutil 直接采集本机 CPU、内存、磁盘、网络等系统指标（无需凭证）">
                  <QuestionCircleOutlined style={{ color: '#999' }} />
                </Tooltip>
              </Col>
            </Row>
          </div>
          )}

          {/* TCP 端口监控 - 仅主机类资产可见 */}
          {hostLikeTypes.includes(assetType) && (
            <div style={{ background: '#fafafa', padding: '12px 16px', borderRadius: 8, marginBottom: 8 }}>
              <Row gutter={16} align="middle" style={{ marginBottom: tcpEnabled ? 8 : 0 }}>
                <Col>
                  <Form.Item name="tcp_enabled" label="TCP 端口检测" valuePropName="checked" style={{ marginBottom: 0 }}>
                    <Switch checkedChildren="开" unCheckedChildren="关" />
                  </Form.Item>
                </Col>
                <Col>
                  <Tooltip title="Agent 通过 TCP Connect 探测目标端口是否开放">
                    <QuestionCircleOutlined style={{ color: '#999' }} />
                  </Tooltip>
                </Col>
              </Row>
              {tcpEnabled && (
              <Form.List name="tcp_ports">
                {(fields, { add, remove }) => (
                  <>
                    <Row gutter={8} style={{ padding: '0 4px' }}>
                      <Col span={8} style={{ color: '#666', fontSize: 12 }}>端口号（1-65535）</Col>
                      <Col span={8} style={{ color: '#666', fontSize: 12 }}>常见端口参考</Col>
                      <Col span={2} style={{ color: '#666', fontSize: 12 }}>操作</Col>
                    </Row>
                    {fields.map(({ key, name, ...restField }) => (
                      <Row key={key} gutter={8} style={{ marginTop: 4 }} align="middle">
                        <Col span={8}>
                          <Form.Item {...restField} name={[name, 'port']} style={{ marginBottom: 0 }}
                            rules={[{ required: true, message: '请输入端口号' }]}>
                            <Input type="number" min={1} max={65535} placeholder="如: 80" />
                          </Form.Item>
                        </Col>
                        <Col span={8}>
                          <Select
                            style={{ width: '100%' }}
                            placeholder="快捷填入"
                            onChange={(val) => {
                              const ports = form.getFieldValue('tcp_ports') || [];
                              ports[name] = { ...ports[name], port: String(val) };
                              form.setFieldsValue({ tcp_ports: ports });
                            }}
                            options={[
                              { value: '80', label: '80 - HTTP' },
                              { value: '443', label: '443 - HTTPS' },
                              { value: '3389', label: '3389 - RDP' },
                              { value: '22', label: '22 - SSH' },
                              { value: '21', label: '21 - FTP' },
                              { value: '3306', label: '3306 - MySQL' },
                              { value: '1433', label: '1433 - MSSQL' },
                              { value: '8080', label: '8080 - HTTP Alt' },
                              { value: '6379', label: '6379 - Redis' },
                            ]}
                          />
                        </Col>
                        <Col span={2}>
                          <MinusCircleOutlined style={{ fontSize: 18, color: '#ff4d4f', cursor: 'pointer' }}
                            onClick={() => remove(name)} />
                        </Col>
                      </Row>
                    ))}
                    <Button type="dashed" onClick={() => add({ port: '' })}
                      block icon={<PlusOutlined />} style={{ marginTop: 8 }}>
                      添加端口
                    </Button>
                  </>
                )}
              </Form.List>
            )}
          </div>
          )}

          {/* Windows 服务运行状态 - 仅主机类资产可见 */}
          {hostLikeTypes.includes(assetType) && (
            <div style={{ background: '#fafafa', padding: '12px 16px', borderRadius: 8, marginBottom: 8 }}>
              <Row gutter={16} align="middle" style={{ marginBottom: serviceEnabled ? 8 : 0 }}>
                <Col>
                  <Form.Item name="service_enabled" label="Windows 服务监控" valuePropName="checked" style={{ marginBottom: 0 }}>
                    <Switch checkedChildren="开" unCheckedChildren="关" />
                  </Form.Item>
                </Col>
                <Col>
                  <span style={{ color: '#faad14', fontSize: 12 }}>⚠ 仅适用于分配给Agent本机资产，且需开启 psutil 本地采集</span>
                  <Tooltip title="依赖 psutil 本地采集，仅当资产 IP 与某个已注册 Agent 的 IP 一致且 psutil 本地采集已开启时可用。Agent 通过 psutil 直接采集本机 Windows 服务的运行状态（如 IIS、SQL Server 等）">
                    <QuestionCircleOutlined style={{ color: '#999' }} />
                  </Tooltip>
                </Col>
              </Row>
              {serviceEnabled && (
              <Form.List name="service_names">
                {(fields, { add, remove }) => (
                  <>
                    <Row gutter={8} style={{ padding: '0 4px' }}>
                      <Col span={10} style={{ color: '#666', fontSize: 12 }}>服务名称（如 W3SVC）</Col>
                      <Col span={8} style={{ color: '#666', fontSize: 12 }}>常用服务参考</Col>
                      <Col span={2} style={{ color: '#666', fontSize: 12 }}>操作</Col>
                    </Row>
                    {fields.map(({ key, name, ...restField }) => (
                      <Row key={key} gutter={8} style={{ marginTop: 4 }} align="middle">
                        <Col span={10}>
                          <Form.Item {...restField} name={[name, 'name']} style={{ marginBottom: 0 }}
                            rules={[{ required: true, message: '请输入服务名称' }]}>
                            <Input placeholder="如: W3SVC" />
                          </Form.Item>
                        </Col>
                        <Col span={8}>
                          <Select
                            style={{ width: '100%' }}
                            placeholder="快捷填入"
                            onChange={(val) => {
                              const svcs = form.getFieldValue('service_names') || [];
                              svcs[name] = { ...svcs[name], name: val };
                              form.setFieldsValue({ service_names: svcs });
                            }}
                            options={[
                              { value: 'W3SVC', label: 'W3SVC - IIS' },
                              { value: 'MSSQLSERVER', label: 'MSSQLSERVER - SQL Server' },
                              { value: 'WinRM', label: 'WinRM - 远程管理' },
                              { value: 'Spooler', label: 'Spooler - 打印服务' },
                              { value: 'DNS', label: 'DNS - DNS Server' },
                              { value: 'Dhcp', label: 'Dhcp - DHCP Server' },
                              { value: 'W32Time', label: 'W32Time - 时间服务' },
                              { value: 'EventLog', label: 'EventLog - 事件日志' },
                              { value: 'MpsSvc', label: 'MpsSvc - 防火墙' },
                              { value: 'wuauserv', label: 'wuauserv - 更新服务' },
                            ]}
                          />
                        </Col>
                        <Col span={2}>
                          <MinusCircleOutlined style={{ fontSize: 18, color: '#ff4d4f', cursor: 'pointer' }}
                            onClick={() => remove(name)} />
                        </Col>
                      </Row>
                    ))}
                    <Button type="dashed" onClick={() => add({ name: '' })}
                      block icon={<PlusOutlined />} style={{ marginTop: 8 }}>
                      添加服务
                    </Button>
                  </>
                )}
              </Form.List>
            )}
          </div>
          )}

          {/* Windows 进程监控 - 仅主机类资产可见 */}
          {hostLikeTypes.includes(assetType) && (
            <div style={{ background: '#fafafa', padding: '12px 16px', borderRadius: 8, marginBottom: 8 }}>
              <Row gutter={16} align="middle" style={{ marginBottom: processEnabled ? 8 : 0 }}>
                <Col>
                  <Form.Item name="process_enabled" label="Windows 进程监控" valuePropName="checked" style={{ marginBottom: 0 }}>
                    <Switch checkedChildren="开" unCheckedChildren="关" />
                  </Form.Item>
                </Col>
                <Col>
                  <span style={{ color: '#faad14', fontSize: 12 }}>⚠ 仅适用于分配给Agent本机资产，且需开启 psutil 本地采集</span>
                  <Tooltip title="依赖 psutil 本地采集，仅当资产 IP 与某个已注册 Agent 的 IP 一致且 psutil 本地采集已开启时可用。Agent 通过 psutil 遍历本机进程列表，检查指定进程是否在运行（如 java.exe、nginx.exe 等）">
                    <QuestionCircleOutlined style={{ color: '#999' }} />
                  </Tooltip>
                </Col>
              </Row>
              {processEnabled && (
              <Form.List name="process_names">
                {(fields, { add, remove }) => (
                  <>
                    <Row gutter={8} style={{ padding: '0 4px' }}>
                      <Col span={10} style={{ color: '#666', fontSize: 12 }}>进程名称（如 java.exe）</Col>
                      <Col span={8} style={{ color: '#666', fontSize: 12 }}>常用进程参考</Col>
                      <Col span={2} style={{ color: '#666', fontSize: 12 }}>操作</Col>
                    </Row>
                    {fields.map(({ key, name, ...restField }) => (
                      <Row key={key} gutter={8} style={{ marginTop: 4 }} align="middle">
                        <Col span={10}>
                          <Form.Item {...restField} name={[name, 'name']} style={{ marginBottom: 0 }}
                            rules={[{ required: true, message: '请输入进程名称' }]}>
                            <Input placeholder="如: java.exe" />
                          </Form.Item>
                        </Col>
                        <Col span={8}>
                          <Select
                            style={{ width: '100%' }}
                            placeholder="快捷填入"
                            onChange={(val) => {
                              const procs = form.getFieldValue('process_names') || [];
                              procs[name] = { ...procs[name], name: val };
                              form.setFieldsValue({ process_names: procs });
                            }}
                            options={[
                              { value: 'java.exe', label: 'java.exe - Java' },
                              { value: 'nginx.exe', label: 'nginx.exe - Nginx' },
                              { value: 'mysql.exe', label: 'mysql.exe - MySQL' },
                              { value: 'redis-server.exe', label: 'redis-server - Redis' },
                              { value: 'node.exe', label: 'node.exe - Node.js' },
                              { value: 'python.exe', label: 'python.exe - Python' },
                              { value: 'tomcat.exe', label: 'tomcat.exe - Tomcat' },
                              { value: 'httpd.exe', label: 'httpd.exe - Apache' },
                              { value: 'w3wp.exe', label: 'w3wp.exe - IIS Worker' },
                              { value: 'sqlservr.exe', label: 'sqlservr.exe - SQL Server' },
                            ]}
                          />
                        </Col>
                        <Col span={2}>
                          <MinusCircleOutlined style={{ fontSize: 18, color: '#ff4d4f', cursor: 'pointer' }}
                            onClick={() => remove(name)} />
                        </Col>
                      </Row>
                    ))}
                    <Button type="dashed" onClick={() => add({ name: '' })}
                      block icon={<PlusOutlined />} style={{ marginTop: 8 }}>
                      添加进程
                    </Button>
                  </>
                )}
              </Form.List>
            )}
          </div>
          )}

          {/* HTTP 端点监控 - 仅主机类资产可见 */}
          {hostLikeTypes.includes(assetType) && (
          <div style={{ background: '#fafafa', padding: '12px 16px', borderRadius: 8 }}>
            <Row gutter={8} align="middle" style={{ marginBottom: 8 }}>
              <Col>
                <Form.Item name="http_enabled" label="HTTP 端点监控" valuePropName="checked" style={{ marginBottom: 0 }}>
                  <Switch checkedChildren="开" unCheckedChildren="关" />
                </Form.Item>
              </Col>
              <Col>
                <Tooltip title="Agent 通过网络发起 HTTP 请求，探测目标 URL 的响应状态码和响应时间">
                  <QuestionCircleOutlined style={{ color: '#999' }} />
                </Tooltip>
              </Col>
            </Row>
            {httpEnabled && (
              <Form.List name="http_endpoints">
                {(fields, { add, remove }) => (
                  <>
                    <Row gutter={8} style={{ padding: '0 4px' }}>
                      <Col span={11} style={{ color: '#666', fontSize: 12 }}>监控 URL</Col>
                      <Col span={4} style={{ color: '#666', fontSize: 12 }}>请求方法</Col>
                      <Col span={4} style={{ color: '#666', fontSize: 12 }}>超时(秒)</Col>
                      <Col span={2} style={{ color: '#666', fontSize: 12 }}>操作</Col>
                    </Row>
                    {fields.map(({ key, name, ...restField }) => (
                      <Row key={key} gutter={8} style={{ marginTop: 4 }} align="middle">
                        <Col span={11}>
                          <Form.Item {...restField} name={[name, 'url']} style={{ marginBottom: 0 }}
                            rules={[{ required: true, message: '请输入URL' }]}>
                            <Input placeholder="如: http://192.168.169.195:8080/api/health" />
                          </Form.Item>
                        </Col>
                        <Col span={4}>
                          <Form.Item {...restField} name={[name, 'method']} style={{ marginBottom: 0 }}>
                            <Select options={[
                              { value: 'GET', label: 'GET' },
                              { value: 'POST', label: 'POST' },
                              { value: 'HEAD', label: 'HEAD' },
                            ]} />
                          </Form.Item>
                        </Col>
                        <Col span={4}>
                          <Form.Item {...restField} name={[name, 'timeout']} style={{ marginBottom: 0 }}>
                            <Input type="number" min={1} max={60} placeholder="10" />
                          </Form.Item>
                        </Col>
                        <Col span={2}>
                          <MinusCircleOutlined style={{ fontSize: 18, color: '#ff4d4f', cursor: 'pointer' }}
                            onClick={() => remove(name)} />
                        </Col>
                      </Row>
                    ))}
                    <Button type="dashed" onClick={() => add({ url: '', method: 'GET', timeout: 10 })}
                      block icon={<PlusOutlined />} style={{ marginTop: 8 }}>
                      添加 URL
                    </Button>
                  </>
                )}
              </Form.List>
            )}
          </div>
          )}
        </Form>
      </Modal>
    </div>
  );
}
