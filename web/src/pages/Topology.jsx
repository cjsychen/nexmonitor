import React, { useState, useEffect, useCallback } from 'react';
import {
  Select, Spin, Space, Typography, Button, Table, Modal, Form, Input, Row, Col,
  Tag, message, Popconfirm, Tooltip, InputNumber, Card,
} from 'antd';
import {
  PlusOutlined, EditOutlined, DeleteOutlined, ReloadOutlined, LinkOutlined,
  ThunderboltOutlined, WifiOutlined, ApartmentOutlined, NodeIndexOutlined,
} from '@ant-design/icons';
import ReactECharts from 'echarts-for-react';
import axios from 'axios';

const { Title, Text } = Typography;

const typeIcons = {
  server: 'roundRect', router: 'circle', switch: 'diamond', firewall: 'triangle',
  vpn_host: 'circle', default: 'roundRect',
};
const statusColors = { online: '#52c41a', offline: '#ff4d4f', unknown: '#d9d9d9' };

const linkTypeOptions = [
  { value: 'ethernet', label: '以太网' },
  { value: 'fiber', label: '光纤专线' },
  { value: 'vpn', label: 'VPN 隧道' },
  { value: 'wireless', label: '无线连接' },
];

const linkTypeIcons = {
  ethernet: <ApartmentOutlined />,
  fiber: <ThunderboltOutlined />,
  vpn: <NodeIndexOutlined />,
  wireless: <WifiOutlined />,
};

const linkTypeColors = {
  ethernet: 'blue',
  fiber: 'purple',
  vpn: 'orange',
  wireless: 'green',
};

const linkStatusOptions = [
  { value: 'online', label: '在线' },
  { value: 'offline', label: '离线' },
  { value: 'unknown', label: '未知' },
];

export default function Topology() {
  const [orgs, setOrgs] = useState([]);
  const [assets, setAssets] = useState([]);
  const [nodes, setNodes] = useState([]);
  const [edges, setEdges] = useState([]);
  const [links, setLinks] = useState([]);
  const [orgId, setOrgId] = useState(null);
  const [loading, setLoading] = useState(false);
  const [linkModalOpen, setLinkModalOpen] = useState(false);
  const [editingLink, setEditingLink] = useState(null);
  const [form] = Form.useForm();

  // 加载组织列表
  useEffect(() => {
    axios.get('/api/v1/assets/organizations').then((r) => setOrgs(r.data || [])).catch(() => {});
  }, []);

  // 加载资产列表
  useEffect(() => {
    axios.get('/api/v1/assets/', { params: { page_size: 1000 } })
      .then((r) => setAssets(r.data.items || r.data || []))
      .catch(() => {});
  }, []);

  const fetchTopology = useCallback(() => {
    setLoading(true);
    const params = orgId ? { org_id: orgId } : {};
    axios.get('/api/v1/topology/nodes', { params })
      .then((r) => {
        setNodes(r.data.nodes || []);
        setEdges(r.data.edges || []);
      }).catch(() => {}).finally(() => setLoading(false));
  }, [orgId]);

  const fetchLinks = useCallback(() => {
    const params = orgId ? { org_id: orgId } : {};
    axios.get('/api/v1/topology/links', { params })
      .then((r) => setLinks(r.data || []))
      .catch(() => {});
  }, [orgId]);

  useEffect(() => { fetchTopology(); fetchLinks(); }, [fetchTopology, fetchLinks]);

  // 图表配置
  const option = {
    tooltip: {
      formatter: (p) => {
        if (p.dataType === 'node') {
          return [
            `{bold|${p.name}}`,
            `IP: ${p.data?.ip || '-'}`,
            `类型: ${p.data?.type || '-'}`,
            `状态: ${p.data?.status || '-'}`,
          ].join('\n');
        }
        if (p.dataType === 'edge') {
          return p.name || '链路';
        }
        return '';
      },
      textStyle: { fontSize: 13 },
    },
    legend: { data: ['在线', '离线', '未知'], top: 8 },
    series: [{
      type: 'graph', layout: 'force', roam: true, draggable: true,
      force: { repulsion: 350, edgeLength: [150, 350], gravity: 0.15 },
      data: nodes.map((n) => ({
        name: n.name,
        symbol: typeIcons[n.asset_type] || typeIcons.default,
        symbolSize: n.asset_type === 'router' || n.asset_type === 'firewall' ? 44 : 36,
        itemStyle: { color: statusColors[n.status] || statusColors.unknown },
        ip: n.ip_address, type: n.asset_type, status: n.status, id: n.id,
        label: { show: true, fontSize: 11, formatter: (p) => p.name.substring(0, 14) },
      })),
      links: (edges.length > 0 ? edges : links.map((l) => ({
        from: l.from?.id, to: l.to?.id,
        link_type: l.link_type, bandwidth_mbps: l.bandwidth_mbps,
        label: l.label, status: l.status,
      }))).map((e) => {
        const fromIdx = nodes.findIndex((n) => Number(n.id) === Number(e.from));
        const toIdx = nodes.findIndex((n) => Number(n.id) === Number(e.to));
        return {
          source: fromIdx >= 0 ? fromIdx : String(e.from),
          target: toIdx >= 0 ? toIdx : String(e.to),
          name: e.label || `${e.link_type || ''} ${e.bandwidth_mbps ? e.bandwidth_mbps + 'M' : ''}`,
          label: {
            show: true,
            formatter: e.label || `${linkTypeOptions.find((o) => o.value === e.link_type)?.label || e.link_type || ''}`,
            fontSize: 10,
            color: '#666',
          },
          symbol: ['circle', 'arrow'],
          symbolSize: [4, 10],
          lineStyle: {
            color: e.status === 'online' ? '#52c41a' : e.status === 'offline' ? '#ff4d4f' : '#1890ff',
            width: 3,
            curveness: 0.15,
            type: e.status === 'unknown' ? 'dashed' : 'solid',
          },
        };
      }),
      categories: [
        { name: '在线', itemStyle: { color: '#52c41a' } },
        { name: '离线', itemStyle: { color: '#ff4d4f' } },
        { name: '未知', itemStyle: { color: '#d9d9d9' } },
      ],
    }],
  };

  // 链路管理操作
  const handleAddLink = () => {
    setEditingLink(null);
    form.resetFields();
    form.setFieldsValue({ link_type: 'ethernet', status: 'unknown' });
    setLinkModalOpen(true);
  };

  const handleEditLink = (record) => {
    setEditingLink(record);
    form.setFieldsValue({
      from_asset_id: record.from?.id,
      to_asset_id: record.to?.id,
      link_type: record.link_type,
      bandwidth_mbps: record.bandwidth_mbps,
      label: record.label,
      status: record.status,
    });
    setLinkModalOpen(true);
  };

  const handleDeleteLink = async (id) => {
    try {
      await axios.delete(`/api/v1/topology/links/${id}`);
      message.success('链路已删除');
      fetchTopology();
      fetchLinks();
    } catch (e) {
      message.error(e.response?.data?.error || '删除失败');
    }
  };

  const handleLinkSubmit = async () => {
    const values = await form.validateFields();
    try {
      if (editingLink) {
        await axios.put(`/api/v1/topology/links/${editingLink.id}`, values);
        message.success('链路已更新');
      } else {
        await axios.post('/api/v1/topology/links', values);
        message.success('链路创建成功');
      }
      setLinkModalOpen(false);
      fetchTopology();
      fetchLinks();
    } catch (e) {
      message.error(e.response?.data?.error || '操作失败');
    }
  };

  // ---------- 表格列定义 ----------
  const linkColumns = [
    {
      title: '#', dataIndex: 'id', key: 'id', width: 60,
      render: (v, _, i) => i + 1,
    },
    {
      title: '源设备', key: 'from', width: 170,
      render: (_, r) => (
        <Space size={4}>
          <Tag color={statusColors[r.from?.status] || 'default'} style={{ margin: 0 }}>
            {r.from?.status === 'online' ? '在线' : r.from?.status === 'offline' ? '离线' : '未知'}
          </Tag>
          <Text>{r.from?.name || '-'}</Text>
        </Space>
      ),
    },
    {
      title: '目标设备', key: 'to', width: 170,
      render: (_, r) => (
        <Space size={4}>
          <Tag color={statusColors[r.to?.status] || 'default'} style={{ margin: 0 }}>
            {r.to?.status === 'online' ? '在线' : r.to?.status === 'offline' ? '离线' : '未知'}
          </Tag>
          <Text>{r.to?.name || '-'}</Text>
        </Space>
      ),
    },
    {
      title: '链路类型', dataIndex: 'link_type', key: 'link_type', width: 120,
      render: (v) => (
        <Tag color={linkTypeColors[v] || 'default'} icon={linkTypeIcons[v]}>
          {linkTypeOptions.find((o) => o.value === v)?.label || v}
        </Tag>
      ),
    },
    {
      title: '带宽 (Mbps)', dataIndex: 'bandwidth_mbps', key: 'bw', width: 100,
      render: (v) => v ? `${v} Mbps` : '-',
    },
    {
      title: '标签', dataIndex: 'label', key: 'label', width: 140,
      render: (v) => v || '-',
    },
    {
      title: '状态', dataIndex: 'status', key: 'status', width: 80,
      render: (v) => (
        <Tag color={v === 'online' ? 'green' : v === 'offline' ? 'red' : 'default'}>
          {v === 'online' ? '在线' : v === 'offline' ? '离线' : '未知'}
        </Tag>
      ),
    },
    {
      title: '操作', key: 'actions', width: 120, fixed: 'right',
      render: (_, record) => (
        <Space size={0}>
          <Tooltip title="编辑链路">
            <Button type="link" size="small" icon={<EditOutlined />} onClick={() => handleEditLink(record)} />
          </Tooltip>
          <Popconfirm title="确认删除此链路？" onConfirm={() => handleDeleteLink(record.id)}>
            <Button type="link" danger size="small" icon={<DeleteOutlined />} />
          </Popconfirm>
        </Space>
      ),
    },
  ];

  return (
    <div>
      {/* ==================== 页头 ==================== */}
      <Space style={{ marginBottom: 16 }} wrap>
        <Title level={4} style={{ margin: 0 }}>
          <LinkOutlined style={{ marginRight: 8 }} />网络拓扑
        </Title>
        <Select
          placeholder="筛选工厂"
          allowClear
          style={{ width: 180 }}
          value={orgId}
          onChange={(v) => setOrgId(v || null)}
          options={orgs.map((o) => ({ value: o.id, label: o.name }))}
        />
        <Button icon={<ReloadOutlined />} onClick={() => { fetchTopology(); fetchLinks(); }}>
          刷新
        </Button>
        <Button type="primary" icon={<PlusOutlined />} onClick={handleAddLink}>
          添加链路
        </Button>
      </Space>

      {/* ==================== 拓扑图 ==================== */}
      <Card style={{ borderRadius: 8, marginBottom: 16 }} bodyStyle={{ padding: '12px 16px' }}>
        {loading ? (
          <Spin size="large" style={{ display: 'block', margin: '180px auto' }} />
        ) : nodes.length === 0 ? (
          <div style={{ textAlign: 'center', padding: 120, color: '#999' }}>
            <p style={{ fontSize: 40, marginBottom: 12 }}><LinkOutlined /></p>
            <p style={{ fontSize: 15 }}>暂无拓扑数据</p>
            <p style={{ fontSize: 13 }}>请先添加资产和链路信息，或切换工厂查看</p>
          </div>
        ) : (
          <ReactECharts option={option} style={{ height: 520 }} notMerge />
        )}
      </Card>

      {/* ==================== 链路列表 ==================== */}
      <Card
        title={<Space><LinkOutlined /> 链路管理 <Tag>{links.length} 条</Tag></Space>}
        extra={
          <Button type="primary" size="small" icon={<PlusOutlined />} onClick={handleAddLink}>
            添加链路
          </Button>
        }
        style={{ borderRadius: 8 }}
      >
        <Table
          dataSource={links}
          columns={linkColumns}
          rowKey="id"
          loading={loading}
          pagination={links.length > 10 ? { pageSize: 10 } : false}
          size="middle"
          scroll={{ x: 960 }}
          locale={{ emptyText: '暂无链路数据，点击"添加链路"开始构建网络拓扑' }}
        />
      </Card>

      {/* ==================== 链路编辑弹窗 ==================== */}
      <Modal
        title={editingLink ? '编辑链路' : '添加链路'}
        open={linkModalOpen}
        onCancel={() => setLinkModalOpen(false)}
        onOk={handleLinkSubmit}
        width={560}
        destroyOnClose
      >
        <Form form={form} layout="vertical" style={{ marginTop: 16 }}>
          <Row gutter={16}>
            <Col span={12}>
              <Form.Item name="from_asset_id" label="源设备" rules={[{ required: true, message: '请选择源设备' }]}>
                <Select
                  showSearch
                  placeholder="选择源设备"
                  filterOption={(input, option) => (option?.label ?? '').toLowerCase().includes(input.toLowerCase())}
                  options={assets.map((a) => ({
                    value: a.id,
                    label: `${a.name} (${a.ip_address})`,
                  }))}
                />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="to_asset_id" label="目标设备" rules={[{ required: true, message: '请选择目标设备' }]}>
                <Select
                  showSearch
                  placeholder="选择目标设备"
                  filterOption={(input, option) => (option?.label ?? '').toLowerCase().includes(input.toLowerCase())}
                  options={assets.map((a) => ({
                    value: a.id,
                    label: `${a.name} (${a.ip_address})`,
                  }))}
                />
              </Form.Item>
            </Col>
          </Row>
          <Row gutter={16}>
            <Col span={12}>
              <Form.Item name="link_type" label="链路类型" rules={[{ required: true }]}>
                <Select options={linkTypeOptions} />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="bandwidth_mbps" label="带宽 (Mbps)">
                <InputNumber min={0} max={1000000} step={100} placeholder="如 1000"
                  style={{ width: '100%' }} addonAfter="Mbps" />
              </Form.Item>
            </Col>
          </Row>
          <Row gutter={16}>
            <Col span={12}>
              <Form.Item name="label" label="链路标签">
                <Input placeholder="如: 总部-工厂A专线" />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="status" label="状态">
                <Select options={linkStatusOptions} />
              </Form.Item>
            </Col>
          </Row>
        </Form>
      </Modal>
    </div>
  );
}
