import React, { useState, useEffect } from 'react';
import { Table, Input, Button, Space, Typography, Tag } from 'antd';
import { ReloadOutlined, SearchOutlined } from '@ant-design/icons';
import axios from 'axios';
import { formatTime } from '../utils/formatTime';

const { Title } = Typography;

const METHOD_COLORS = { POST: 'green', PUT: 'blue', PATCH: 'orange', DELETE: 'red' };

export default function AuditLogs() {
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(false);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(20);
  const [username, setUsername] = useState('');
  const [action, setAction] = useState('');

  const fetchData = async (p = page, size = pageSize) => {
    setLoading(true);
    try {
      const resp = await axios.get('/api/v1/system/audit', {
        params: { page: p, page_size: size, username: username || undefined, action: action || undefined },
      });
      setRows(resp.data.items || []);
      setTotal(resp.data.total || 0);
    } catch (e) {
      // 统一由全局拦截处理 401
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { fetchData(page, pageSize); }, [page, pageSize]);

  const columns = [
    { title: '时间', dataIndex: 'created_at', width: 180, render: (v) => formatTime(v) },
    { title: '操作人', dataIndex: 'username', width: 120 },
    {
      title: '动作', dataIndex: 'action', ellipsis: true,
      render: (v) => <span style={{ fontSize: 12 }}>{v}</span>,
    },
    {
      title: '方法', dataIndex: 'method', width: 90,
      render: (v) => <Tag color={METHOD_COLORS[v] || 'default'}>{v}</Tag>,
    },
    { title: '状态码', dataIndex: 'status_code', width: 90 },
    { title: '来源IP', dataIndex: 'ip', width: 140 },
  ];

  return (
    <div>
      <Title level={4} style={{ marginBottom: 16 }}>操作审计</Title>
      <Space style={{ marginBottom: 16 }} wrap>
        <Input
          placeholder="用户名"
          value={username}
          onChange={(e) => setUsername(e.target.value)}
          style={{ width: 180 }}
          allowClear
        />
        <Input
          placeholder="动作关键字（如 /api/v1/users）"
          value={action}
          onChange={(e) => setAction(e.target.value)}
          style={{ width: 260 }}
          allowClear
        />
        <Button icon={<SearchOutlined />} type="primary" onClick={() => { setPage(1); fetchData(1, pageSize); }}>
          查询
        </Button>
        <Button icon={<ReloadOutlined />} onClick={() => fetchData(page, pageSize)}>刷新</Button>
      </Space>
      <Table
        rowKey="id"
        size="small"
        loading={loading}
        columns={columns}
        dataSource={rows}
        pagination={{
          current: page,
          pageSize,
          total,
          showSizeChanger: true,
          showTotal: (t) => `共 ${t} 条`,
          onChange: (p, size) => { setPage(p); setPageSize(size); },
        }}
      />
    </div>
  );
}