import React, { useState, useEffect } from 'react';
import {
  Table, Button, Tag, Space, Modal, Form, Input, Select, message, Popconfirm, Typography, Tree, Row, Col, Tooltip
} from 'antd';
import {
  PlusOutlined, ReloadOutlined, EditOutlined, DeleteOutlined, ApartmentOutlined,
  HomeOutlined, BankOutlined, TeamOutlined,
} from '@ant-design/icons';
import axios from 'axios';

const { Title } = Typography;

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

function buildTreeData(orgs, parentId = null) {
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
      children: buildTreeData(orgs, o.id),
    }));
}

export default function OrganizationManager() {
  const [orgs, setOrgs] = useState([]);
  const [loading, setLoading] = useState(false);
  const [modalOpen, setModalOpen] = useState(false);
  const [editingOrg, setEditingOrg] = useState(null);
  const [form] = Form.useForm();
  const [selectedOrg, setSelectedOrg] = useState(null);

  const fetchOrgs = async () => {
    setLoading(true);
    try {
      const resp = await axios.get('/api/v1/assets/organizations');
      setOrgs(resp.data || []);
    } catch (e) {
      message.error('获取组织数据失败');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { fetchOrgs(); }, []);

  const handleCreate = () => {
    setEditingOrg(null);
    form.resetFields();
    form.setFieldsValue({ org_type: 'factory', status: 'active' });
    setModalOpen(true);
  };

  const handleEdit = (record) => {
    setEditingOrg(record);
    form.setFieldsValue({
      name: record.name,
      parent_id: record.parent_id || undefined,
      org_type: record.org_type,
      location: record.location,
      contact: record.contact,
      contact_phone: record.contact_phone,
      status: record.status,
    });
    setModalOpen(true);
  };

  const handleSubmit = async () => {
    const values = await form.validateFields();
    try {
      if (editingOrg) {
        await axios.put(`/api/v1/assets/organizations/${editingOrg.id}`, values);
        message.success('组织信息已更新');
      } else {
        await axios.post('/api/v1/assets/organizations', values);
        message.success('组织创建成功');
      }
      setModalOpen(false);
      setSelectedOrg(null);
      fetchOrgs();
    } catch (e) {
      message.error(e.response?.data?.error || '操作失败');
    }
  };

  const handleDelete = async (id) => {
    try {
      await axios.delete(`/api/v1/assets/organizations/${id}`);
      message.success('组织已删除');
      setSelectedOrg(null);
      fetchOrgs();
    } catch (e) {
      const err = e.response?.data;
      if (err?.asset_count !== undefined) {
        message.error(
          `无法删除: 该组织下有 ${err.asset_count} 个资产和 ${err.agent_count} 个Agent，请先迁移或删除它们`,
          6
        );
      } else {
        message.error(err?.error || '删除失败');
      }
    }
  };

  const getParentOptions = () => {
    const excludeId = editingOrg?.id;
    return orgs
      .filter((o) => o.id !== excludeId)
      .map((o) => ({
        value: o.id,
        label: `${orgTypeLabels[o.org_type] || o.org_type} - ${o.name}`,
      }));
  };

  const columns = [
    { title: 'ID', dataIndex: 'id', key: 'id', width: 60 },
    { title: '名称', dataIndex: 'name', key: 'name', width: 200 },
    {
      title: '类型', dataIndex: 'org_type', key: 'org_type', width: 90,
      render: (v) => (
        <Tag color={orgTypeColors[v] || 'default'} icon={orgTypeIcons[v]}>
          {orgTypeLabels[v] || v}
        </Tag>
      ),
    },
    {
      title: '上级组织', dataIndex: 'parent_id', key: 'parent', width: 150,
      render: (v) => {
        if (!v) return <Tag>顶级</Tag>;
        const p = orgs.find((o) => o.id === v);
        return p ? p.name : '-';
      },
    },
    { title: '所在地', dataIndex: 'location', key: 'location', width: 150, render: (v) => v || '-' },
    { title: '联系人', dataIndex: 'contact', key: 'contact', width: 100, render: (v) => v || '-' },
    { title: '电话', dataIndex: 'contact_phone', key: 'phone', width: 130, render: (v) => v || '-' },
    {
      title: '状态', dataIndex: 'status', key: 'status', width: 80,
      render: (v) => <Tag color={v === 'active' ? 'green' : 'red'}>{v === 'active' ? '正常' : '停用'}</Tag>,
    },
    {
      title: '操作', key: 'actions', width: 120, fixed: 'right',
      render: (_, r) => (
        <Space size={0}>
          <Tooltip title="编辑"><Button type="link" size="small" icon={<EditOutlined />} onClick={() => handleEdit(r)} /></Tooltip>
          <Popconfirm
            title="确认删除此组织?"
            description="删除前请确保该组织下没有资产和Agent"
            onConfirm={() => handleDelete(r.id)}
          >
            <Button type="link" danger size="small" icon={<DeleteOutlined />} />
          </Popconfirm>
        </Space>
      ),
    },
  ];

  return (
    <div>
      <Space style={{ marginBottom: 16 }}>
        <Title level={4} style={{ margin: 0, marginRight: 16 }}>组织架构维护</Title>
        <Button type="primary" icon={<PlusOutlined />} onClick={handleCreate}>新建组织</Button>
        <Button icon={<ReloadOutlined />} onClick={fetchOrgs}>刷新</Button>
      </Space>
      <div style={{ marginBottom: 12, color: '#888' }}>
        共 {orgs.length} 个组织 | 正常: {orgs.filter((o) => o.status === 'active').length} | 停用: {orgs.filter((o) => o.status === 'disabled').length}
      </div>

      <Row gutter={24}>
        {/* 左侧：组织树 */}
        <Col span={6}>
          <div style={{
            background: '#fff', padding: 16, borderRadius: 8,
            border: '1px solid #f0f0f0', minHeight: 400,
          }}>
            <div style={{ marginBottom: 8, fontWeight: 500, color: '#333' }}>
              <ApartmentOutlined /> 组织树
            </div>
            {buildTreeData(orgs).length > 0 ? (
              <Tree
                treeData={buildTreeData(orgs)}
                selectedKeys={selectedOrg ? [selectedOrg] : []}
                onSelect={(keys) => setSelectedOrg(keys[0] || null)}
                defaultExpandAll
                showLine={{ showLeafIcon: false }}
              />
            ) : (
              <p style={{ color: '#999', marginTop: 16 }}>暂无组织数据</p>
            )}
          </div>
        </Col>

        {/* 右侧：列表 */}
        <Col span={18}>
          <Table
            dataSource={orgs}
            columns={columns}
            rowKey="id"
            loading={loading}
            pagination={{ pageSize: 20 }}
            scroll={{ x: 1100 }}
            rowClassName={(record) => selectedOrg === record.id ? 'ant-table-row-selected' : ''}
            onRow={(record) => ({
              onClick: () => setSelectedOrg(record.id === selectedOrg ? null : record.id),
              style: { cursor: 'pointer' },
            })}
          />
        </Col>
      </Row>

      {/* 创建/编辑弹窗 */}
      <Modal
        title={editingOrg ? '编辑组织' : '新建组织'}
        open={modalOpen}
        onCancel={() => setModalOpen(false)}
        onOk={handleSubmit}
        width={560}
        destroyOnClose
      >
        <Form form={form} layout="vertical" style={{ marginTop: 16 }}>
          <Row gutter={16}>
            <Col span={14}>
              <Form.Item name="name" label="组织名称" rules={[{ required: true, message: '请输入组织名称' }]}>
                <Input placeholder="例如: 华南工厂" />
              </Form.Item>
            </Col>
            <Col span={10}>
              <Form.Item name="org_type" label="组织类型" rules={[{ required: true }]}>
                <Select options={[
                  { value: 'group', label: '🏢 集团' },
                  { value: 'factory', label: '🏭 工厂' },
                  { value: 'department', label: '👥 部门' },
                ]} />
              </Form.Item>
            </Col>
          </Row>
          <Form.Item name="parent_id" label="上级组织">
            <Select
              placeholder="无上级（顶级组织）"
              allowClear
              showSearch
              filterOption={(input, option) => (option?.label ?? '').toLowerCase().includes(input.toLowerCase())}
              options={getParentOptions()}
            />
          </Form.Item>
          <Row gutter={16}>
            <Col span={12}>
              <Form.Item name="location" label="所在地">
                <Input placeholder="如: 广东省深圳市" />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="status" label="状态">
                <Select options={[
                  { value: 'active', label: '正常' },
                  { value: 'disabled', label: '停用' },
                ]} />
              </Form.Item>
            </Col>
          </Row>
          <Row gutter={16}>
            <Col span={12}>
              <Form.Item name="contact" label="联系人">
                <Input placeholder="负责人姓名" />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="contact_phone" label="联系电话">
                <Input placeholder="手机或座机" />
              </Form.Item>
            </Col>
          </Row>
        </Form>
      </Modal>
    </div>
  );
}
