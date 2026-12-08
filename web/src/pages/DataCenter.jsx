import React, { useEffect, useRef, useState } from 'react';
import {
  Row, Col, Tree, Button, Space, Tag, Card, Progress, Empty, Select,
  Modal, Form, Input, InputNumber, message, Drawer, Table, Statistic,
  Tooltip, Divider, Descriptions,
} from 'antd';
import {
  ApartmentOutlined, HomeOutlined, BankOutlined, TeamOutlined,
  PlusOutlined, ReloadOutlined, EditOutlined, DeleteOutlined,
  ClusterOutlined, CloudServerOutlined, DatabaseOutlined,
  ApiOutlined, ThunderboltOutlined, AlertOutlined,
} from '@ant-design/icons';
import axios from 'axios';
import useSocket from '../hooks/useSocket';

const assetTypeLabels = {
  server: '服务器', desktop: '台式机', laptop: '笔记本',
  router: '路由器', switch: '交换机', firewall: '防火墙',
  vpn_host: 'VPN设备', printer: '打印机', storage: '存储',
  ups: 'UPS', pdu: 'PDU', patch_panel: '配线架', sensor: '传感器',
  other: '其他',
};

const statusMeta = {
  online: { color: 'green', label: '在线', bg: '#f6ffed', border: '#b7eb8f' },
  offline: { color: 'red', label: '离线', bg: '#fff1f0', border: '#ffa39e' },
  unknown: { color: 'default', label: '未知', bg: '#fafafa', border: '#e8e8e8' },
  maintenance: { color: 'orange', label: '维护', bg: '#fff7e6', border: '#ffd591' },
};

const rackStatusMeta = {
  active: { color: 'green', label: '正常' },
  disabled: { color: 'red', label: '停用' },
  maintenance: { color: 'orange', label: '维护' },
};

const orgTypeIcons = {
  group: <HomeOutlined />,
  factory: <BankOutlined />,
  department: <TeamOutlined />,
};

const orgTypeLabels = { group: '集团', factory: '工厂', department: '部门' };
const orgTypeColors = { group: 'red', factory: 'blue', department: 'green' };

function readUser(token) {
  try {
    return token ? JSON.parse(atob(token.split('.')[1])) : {};
  } catch (e) {
    return {};
  }
}

function orgTreeData(orgs, parentId = null) {
  return orgs
    .filter((o) => o.parent_id === parentId)
    .sort((a, b) => a.id - b.id)
    .map((o) => ({
      key: o.id,
      title: (
        <Space size={4}>
          <span style={{ color: '#666' }}>{orgTypeIcons[o.org_type] || <ApartmentOutlined />}</span>
          <Tag color={orgTypeColors[o.org_type] || 'default'} style={{ margin: 0 }}>
            {orgTypeLabels[o.org_type] || o.org_type}
          </Tag>
          <span>{o.name}</span>
          {o.status === 'disabled' && (
            <Tag color="red" style={{ margin: 0, fontSize: 11 }}>已停用</Tag>
          )}
        </Space>
      ),
      children: orgTreeData(orgs, o.id),
    }));
}

function formatPercent(value) {
  return typeof value === 'number' ? `${value.toFixed(1)}%` : '-';
}

function RackCard({ rack, isAdmin, onOpen, onEdit }) {
  const status = rackStatusMeta[rack.status] || rackStatusMeta.active;
  const usage = rack.usage || {};
  const summary = rack.summary || {};
  return (
    <Card
      size="small"
      hoverable
      onClick={onOpen}
      style={{
        borderLeft: `4px solid ${status.color === 'green' ? '#52c41a' : status.color === 'red' ? '#ff4d4f' : '#fa8c16'}`,
        minHeight: 132,
      }}
    >
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <Space size={6}>
          <ClusterOutlined style={{ color: '#1677ff' }} />
          <b>{rack.name}</b>
        </Space>
        <Tag color={status.color} style={{ margin: 0 }}>{status.label}</Tag>
      </div>
      <div style={{ marginTop: 10 }}>
        <Progress
          percent={usage.usage_percent || 0}
          size="small"
          strokeColor={usage.usage_percent > 85 ? '#ff4d4f' : '#1677ff'}
        />
        <div style={{ fontSize: 12, color: '#666' }}>
          U {usage.used_u || 0} / {rack.u_capacity}U
        </div>
      </div>
      <Space size={4} wrap style={{ marginTop: 8 }}>
        <Tag color="green" style={{ margin: 0 }}>在线 {summary.online || 0}</Tag>
        <Tag color="red" style={{ margin: 0 }}>离线 {summary.offline || 0}</Tag>
        {summary.active_alerts > 0 && (
          <Tag color="volcano" style={{ margin: 0 }}>告警 {summary.active_alerts}</Tag>
        )}
      </Space>
      {isAdmin && (
        <div style={{ marginTop: 8 }} onClick={(e) => e.stopPropagation()}>
          <Button type="link" size="small" icon={<EditOutlined />} onClick={() => onEdit(rack)}>
            编辑
          </Button>
        </div>
      )}
    </Card>
  );
}

export default function DataCenter() {
  const token = localStorage.getItem('nexmonitor_token');
  const currentUser = readUser(token);
  const isAdmin = currentUser?.role === 'admin';

  const [organizations, setOrganizations] = useState([]);
  const [selectedOrg, setSelectedOrg] = useState(null);
  const [rooms, setRooms] = useState([]);
  const [selectedRoom, setSelectedRoom] = useState(null);
  const [layout, setLayout] = useState(null);
  const [overview, setOverview] = useState(null);
  const [loading, setLoading] = useState(false);

  const [rackDetail, setRackDetail] = useState(null);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [assetModal, setAssetModal] = useState(null);

  const [roomModalOpen, setRoomModalOpen] = useState(false);
  const [rackModalOpen, setRackModalOpen] = useState(false);
  const [placementOpen, setPlacementOpen] = useState(false);
  const [editingRoom, setEditingRoom] = useState(null);
  const [editingRack, setEditingRack] = useState(null);
  const [movingAsset, setMovingAsset] = useState(null);
  const [placeableAssets, setPlaceableAssets] = useState([]);
  const [submitting, setSubmitting] = useState(false);

  const [roomForm] = Form.useForm();
  const [rackForm] = Form.useForm();
  const [placementForm] = Form.useForm();

  const currentRoomRef = useRef(null);
  const currentRackRef = useRef(null);
  const { socket } = useSocket(token);

  useEffect(() => { currentRoomRef.current = selectedRoom; }, [selectedRoom]);
  useEffect(() => { currentRackRef.current = rackDetail?.rack?.id || null; }, [rackDetail]);

  const fetchOrgs = async () => {
    try {
      const resp = await axios.get('/api/v1/assets/organizations');
      let all = resp.data || [];
      if (!isAdmin) {
        // 非管理员只展示本组织及下级组织，并把本组织作为树根
        try {
          const meResp = await axios.get('/api/v1/users/me');
          const orgId = meResp.data?.org_id;
          if (orgId) {
            const ids = new Set([orgId]);
            let changed = true;
            while (changed) {
              changed = false;
              all.forEach((o) => {
                if (ids.has(o.parent_id) && !ids.has(o.id)) {
                  ids.add(o.id);
                  changed = true;
                }
              });
            }
            all = all
              .filter((o) => ids.has(o.id))
              .map((o) => (o.id === orgId ? { ...o, parent_id: null } : o));
            setSelectedOrg((prev) => prev || orgId);
          } else {
            all = [];
          }
        } catch (e) {
          // 获取个人信息失败时保留组织列表，后端仍会做数据范围校验
        }
      }
      setOrganizations(all);
    } catch (e) {
      message.error('获取组织架构失败');
    }
  };

  const fetchRooms = async (orgId) => {
    setLoading(true);
    try {
      const params = orgId ? { org_id: orgId } : {};
      const resp = await axios.get('/api/v1/datacenter/rooms', { params });
      const items = resp.data.items || [];
      setRooms(items);
      setSelectedRoom((prev) => {
        if (prev && items.some((r) => r.id === prev)) return prev;
        return items[0]?.id || null;
      });
    } catch (e) {
      message.error(e.response?.data?.error || '获取机房列表失败');
    } finally {
      setLoading(false);
    }
  };

  const fetchOverview = async () => {
    try {
      const resp = await axios.get('/api/v1/datacenter/overview');
      setOverview(resp.data);
    } catch (e) {
      // 概览失败不影响主流程
    }
  };

  const fetchLayout = async (roomId) => {
    if (!roomId) {
      setLayout(null);
      return;
    }
    try {
      const resp = await axios.get(`/api/v1/datacenter/rooms/${roomId}/layout`);
      setLayout(resp.data);
    } catch (e) {
      message.error(e.response?.data?.error || '获取机房布局失败');
      setLayout(null);
    }
  };

  const fetchRack = async (rackId) => {
    if (!rackId) return;
    try {
      const resp = await axios.get(`/api/v1/datacenter/racks/${rackId}`);
      setRackDetail(resp.data);
    } catch (e) {
      message.error(e.response?.data?.error || '获取机柜详情失败');
    }
  };

  useEffect(() => {
    fetchOrgs();
    fetchOverview();
  }, []);

  useEffect(() => {
    fetchRooms(selectedOrg);
  }, [selectedOrg]);

  useEffect(() => {
    fetchLayout(selectedRoom);
  }, [selectedRoom]);

  useEffect(() => {
    if (!socket) return undefined;
    let timer = null;
    const refresh = () => {
      if (timer) clearTimeout(timer);
      timer = setTimeout(() => {
        if (currentRoomRef.current) fetchLayout(currentRoomRef.current);
        if (currentRackRef.current) fetchRack(currentRackRef.current);
        fetchOverview();
      }, 800);
    };
    socket.on('metrics_update', refresh);
    socket.on('alert_notification', refresh);
    socket.on('asset_status_change', refresh);
    return () => {
      if (timer) clearTimeout(timer);
      socket.off('metrics_update', refresh);
      socket.off('alert_notification', refresh);
      socket.off('asset_status_change', refresh);
    };
  }, [socket]);

  const selectedRoomObj = rooms.find((r) => r.id === selectedRoom);

  const refreshAll = () => {
    fetchRooms(selectedOrg);
    fetchOverview();
    if (selectedRoom) fetchLayout(selectedRoom);
    if (rackDetail?.rack?.id) fetchRack(rackDetail.rack.id);
  };

  const openRack = (rackId) => {
    setDrawerOpen(true);
    setRackDetail(null);
    fetchRack(rackId);
  };

  // ── 机房表单 ──
  const openCreateRoom = () => {
    setEditingRoom(null);
    roomForm.resetFields();
    roomForm.setFieldsValue({ rows: 4, cols: 6, org_id: selectedOrg || undefined });
    setRoomModalOpen(true);
  };

  const openEditRoom = () => {
    if (!selectedRoomObj) return;
    setEditingRoom(selectedRoomObj);
    roomForm.setFieldsValue({
      org_id: selectedRoomObj.org_id,
      name: selectedRoomObj.name,
      code: selectedRoomObj.code,
      location: selectedRoomObj.location,
      rows: selectedRoomObj.rows,
      cols: selectedRoomObj.cols,
      status: selectedRoomObj.status,
      description: selectedRoomObj.description,
    });
    setRoomModalOpen(true);
  };

  const submitRoom = async () => {
    try {
      const values = await roomForm.validateFields();
      setSubmitting(true);
      if (editingRoom) {
        await axios.put(`/api/v1/datacenter/rooms/${editingRoom.id}`, values);
        message.success('机房已更新');
        await fetchRooms(selectedOrg);
      } else {
        const resp = await axios.post('/api/v1/datacenter/rooms', values);
        message.success('机房已创建');
        setSelectedOrg(values.org_id);
        setSelectedRoom(resp.data.room?.id || null);
        await fetchRooms(values.org_id);
      }
      setRoomModalOpen(false);
      fetchOverview();
    } catch (e) {
      if (e?.errorFields) return;
      message.error(e.response?.data?.error || '保存机房失败');
    } finally {
      setSubmitting(false);
    }
  };

  const deleteRoom = () => {
    if (!selectedRoomObj) return;
    Modal.confirm({
      title: '删除机房',
      content: `确定删除「${selectedRoomObj.name}」吗？机房下有柜时不能删除。`,
      okButtonProps: { danger: true },
      onOk: async () => {
        try {
          await axios.delete(`/api/v1/datacenter/rooms/${selectedRoomObj.id}`);
          message.success('机房已删除');
          setSelectedRoom(null);
          await fetchRooms(selectedOrg);
          fetchOverview();
        } catch (e) {
          message.error(e.response?.data?.error || '删除机房失败');
        }
      },
    });
  };

  // ── 机柜表单 ──
  const openCreateRack = () => {
    setEditingRack(null);
    rackForm.resetFields();
    rackForm.setFieldsValue({
      u_capacity: 42, row_no: 1, col_no: 1, status: 'active',
    });
    setRackModalOpen(true);
  };

  const openEditRack = (rack) => {
    setEditingRack(rack);
    rackForm.setFieldsValue({
      name: rack.name,
      u_capacity: rack.u_capacity,
      row_no: rack.row_no,
      col_no: rack.col_no,
      width_mm: rack.width_mm,
      depth_mm: rack.depth_mm,
      power_capacity_kw: rack.power_capacity_kw,
      status: rack.status,
      description: rack.description,
    });
    setRackModalOpen(true);
  };

  const submitRack = async () => {
    try {
      const values = await rackForm.validateFields();
      setSubmitting(true);
      if (editingRack) {
        await axios.put(`/api/v1/datacenter/racks/${editingRack.id}`, values);
        message.success('机柜已更新');
      } else {
        await axios.post('/api/v1/datacenter/racks', { ...values, room_id: selectedRoom });
        message.success('机柜已创建');
      }
      setRackModalOpen(false);
      await fetchLayout(selectedRoom);
      await fetchRooms(selectedOrg);
      fetchOverview();
    } catch (e) {
      if (e?.errorFields) return;
      message.error(e.response?.data?.error || '保存机柜失败');
    } finally {
      setSubmitting(false);
    }
  };

  const deleteRack = (rack) => {
    Modal.confirm({
      title: '删除机柜',
      content: `确定删除「${rack.name}」吗？机柜下有资产时不能删除。`,
      okButtonProps: { danger: true },
      onOk: async () => {
        try {
          await axios.delete(`/api/v1/datacenter/racks/${rack.id}`);
          message.success('机柜已删除');
          await fetchLayout(selectedRoom);
          await fetchRooms(selectedOrg);
          fetchOverview();
        } catch (e) {
          message.error(e.response?.data?.error || '删除机柜失败');
        }
      },
    });
  };

  // ── 上架 / 移动 / 下架 ──
  const fetchPlaceableAssets = async (rackId) => {
    try {
      const resp = await axios.get(`/api/v1/datacenter/racks/${rackId}/placeable-assets`);
      setPlaceableAssets(resp.data.items || []);
    } catch (e) {
      setPlaceableAssets([]);
      message.error(e.response?.data?.error || '获取可上架资产失败');
    }
  };

  const openPlacement = async (uStart = 1) => {
    if (!rackDetail?.rack?.id) return;
    setMovingAsset(null);
    placementForm.resetFields();
    placementForm.setFieldsValue({ u_start: uStart, u_height: 1 });
    setPlacementOpen(true);
    await fetchPlaceableAssets(rackDetail.rack.id);
  };

  const openMove = (asset) => {
    setMovingAsset(asset);
    placementForm.resetFields();
    placementForm.setFieldsValue({
      u_start: asset.u_start,
      u_height: asset.u_height || 1,
    });
    setPlacementOpen(true);
  };

  const submitPlacement = async () => {
    if (!rackDetail?.rack?.id) return;
    try {
      const values = await placementForm.validateFields();
      setSubmitting(true);
      if (movingAsset) {
        await axios.put(
          `/api/v1/datacenter/racks/${rackDetail.rack.id}/assets/${movingAsset.id}`,
          { u_start: values.u_start, u_height: values.u_height },
        );
        message.success('移动成功');
      } else {
        await axios.post(
          `/api/v1/datacenter/racks/${rackDetail.rack.id}/assets`,
          { asset_id: values.asset_id, u_start: values.u_start, u_height: values.u_height },
        );
        message.success('上架成功');
      }
      setPlacementOpen(false);
      await fetchRack(rackDetail.rack.id);
      if (selectedRoom) await fetchLayout(selectedRoom);
      await fetchRooms(selectedOrg);
      fetchOverview();
    } catch (e) {
      if (e?.errorFields) return;
      message.error(e.response?.data?.error || '操作失败');
    } finally {
      setSubmitting(false);
    }
  };

  const handleUnplace = (asset) => {
    if (!rackDetail?.rack?.id) return;
    Modal.confirm({
      title: '下架设备',
      content: `确定将「${asset.name}」从机柜下架吗？`,
      okButtonProps: { danger: true },
      onOk: async () => {
        try {
          await axios.delete(
            `/api/v1/datacenter/racks/${rackDetail.rack.id}/assets/${asset.id}`,
          );
          message.success('已下架');
          await fetchRack(rackDetail.rack.id);
          if (selectedRoom) await fetchLayout(selectedRoom);
          await fetchRooms(selectedOrg);
          fetchOverview();
        } catch (e) {
          message.error(e.response?.data?.error || '下架失败');
        }
      },
    });
  };

  const capacity = rackDetail?.rack?.u_capacity || 42;

  const rackColumns = [
    {
      title: 'U位', key: 'u', width: 90,
      render: (_, a) => (a.u_height > 1 ? `U${a.u_start}-U${a.u_start + a.u_height - 1}` : `U${a.u_start}`),
    },
    { title: '资产', dataIndex: 'name', key: 'name', ellipsis: true },
    {
      title: '类型', dataIndex: 'asset_type', key: 'type', width: 80,
      render: (v) => assetTypeLabels[v] || v,
    },
    { title: 'IP', dataIndex: 'ip_address', key: 'ip', width: 120 },
    {
      title: '状态', dataIndex: 'status', key: 'status', width: 70,
      render: (v) => {
        const st = statusMeta[v] || statusMeta.unknown;
        return <Tag color={st.color}>{st.label}</Tag>;
      },
    },
    {
      title: 'CPU', key: 'cpu', width: 70,
      render: (_, a) => formatPercent(a.latest?.cpu_percent),
    },
    {
      title: '内存', key: 'mem', width: 70,
      render: (_, a) => formatPercent(a.latest?.mem_percent),
    },
    {
      title: '磁盘', key: 'disk', width: 70,
      render: (_, a) => formatPercent(a.latest?.disk_percent),
    },
    {
      title: '告警', key: 'alerts', width: 60,
      render: (_, a) => (a.alerts?.active > 0
        ? <Tag color="volcano">{a.alerts.active}</Tag>
        : '-'),
    },
    ...(isAdmin ? [{
      title: '操作', key: 'actions', width: 120,
      render: (_, a) => (
        <Space size={0}>
          <Button type="link" size="small" onClick={() => openMove(a)}>移动</Button>
          <Button type="link" size="small" danger onClick={() => handleUnplace(a)}>下架</Button>
        </Space>
      ),
    }] : []),
  ];

  return (
    <div>
      <Row gutter={16}>
        <Col span={6}>
          <div style={{ background: '#fff', padding: 16, borderRadius: 8, border: '1px solid #f0f0f0' }}>
            <div style={{ fontWeight: 500, color: '#333', fontSize: 14, marginBottom: 12 }}>
              <ApartmentOutlined style={{ marginRight: 6 }} /> 组织架构
            </div>
            {orgTreeData(organizations).length > 0 ? (
              <Tree
                treeData={orgTreeData(organizations)}
                selectedKeys={selectedOrg ? [selectedOrg] : []}
                onSelect={(keys) => setSelectedOrg(keys.length ? keys[0] : null)}
                defaultExpandAll
                showLine={{ showLeafIcon: false }}
              />
            ) : <p style={{ color: '#999' }}>暂无组织数据</p>}
          </div>
        </Col>

        <Col span={18}>
          <Card bodyStyle={{ padding: 16 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
              <Space wrap>
                <b style={{ fontSize: 16 }}>机房监控</b>
                <Select
                  style={{ minWidth: 220 }}
                  placeholder="选择机房"
                  value={selectedRoom || undefined}
                  onChange={setSelectedRoom}
                  options={rooms.map((r) => ({
                    value: r.id,
                    label: `${r.name}${r.code ? `（${r.code}）` : ''}`,
                  }))}
                />
                {selectedRoomObj && (
                  <Tag color={selectedRoomObj.status === 'active' ? 'green' : 'red'}>
                    {selectedRoomObj.status === 'active' ? '启用' : '停用'}
                  </Tag>
                )}
                {isAdmin && selectedRoomObj && (
                  <Space size={0}>
                    <Button type="link" size="small" icon={<EditOutlined />} onClick={openEditRoom}>编辑机房</Button>
                    <Button type="link" size="small" danger icon={<DeleteOutlined />} onClick={deleteRoom}>删除</Button>
                  </Space>
                )}
              </Space>
              <Space>
                {isAdmin && (
                  <Button type="primary" icon={<PlusOutlined />} onClick={openCreateRoom}>
                    新建机房
                  </Button>
                )}
                <Button icon={<ReloadOutlined />} onClick={refreshAll}>刷新</Button>
              </Space>
            </div>

            {overview && (
              <>
                <Divider style={{ margin: '12px 0' }} />
                <Row gutter={16}>
                  <Col span={6}><Statistic title="机房" value={overview.room_count} suffix="个" /></Col>
                  <Col span={6}><Statistic title="机柜" value={overview.rack_count} suffix="个" /></Col>
                  <Col span={6}><Statistic title="在架设备" value={overview.asset_count} suffix="台" /></Col>
                  <Col span={6}>
                    <Statistic
                      title="活跃告警"
                      value={overview.active_alerts}
                      suffix="条"
                      valueStyle={{ color: overview.active_alerts ? '#cf1322' : undefined }}
                    />
                  </Col>
                </Row>
              </>
            )}

            <Divider style={{ margin: '12px 0' }} />

            {!selectedRoom ? (
              <Empty description="暂无机房数据">
                {isAdmin && (
                  <Button type="primary" icon={<PlusOutlined />} onClick={openCreateRoom}>
                    新建机房
                  </Button>
                )}
              </Empty>
            ) : (
              <>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
                  <Space>
                    <span style={{ color: '#666' }}>
                      {selectedRoomObj?.location || '未填写位置'}
                    </span>
                    {layout?.racks && (
                      <Tag color="blue">{layout.racks.length} 个机柜</Tag>
                    )}
                  </Space>
                  {isAdmin && (
                    <Button icon={<PlusOutlined />} onClick={openCreateRack}>新建机柜</Button>
                  )}
                </div>

                {layout ? (
                  <div
                    style={{
                      display: 'grid',
                      gridTemplateColumns: `repeat(${layout.room.cols || 1}, minmax(150px, 1fr))`,
                      gap: 12,
                    }}
                  >
                    {Array.from({ length: layout.room.rows || 1 }).flatMap((_, r) => (
                      Array.from({ length: layout.room.cols || 1 }).map((_, c) => {
                        const rack = (layout.racks || []).find(
                          (x) => x.row_no === r + 1 && x.col_no === c + 1,
                        );
                        if (!rack) {
                          return (
                            <div
                              key={`empty-${r}-${c}`}
                              style={{
                                border: '1px dashed #e5e5e5', borderRadius: 8,
                                minHeight: 132, display: 'flex', alignItems: 'center',
                                justifyContent: 'center', color: '#bbb', fontSize: 12,
                              }}
                            >
                              空位
                            </div>
                          );
                        }
                        return (
                          <RackCard
                            key={rack.id}
                            rack={rack}
                            isAdmin={isAdmin}
                            onOpen={() => openRack(rack.id)}
                            onEdit={() => openEditRack(rack)}
                          />
                        );
                      })
                    ))}
                  </div>
                ) : (
                  <div style={{ padding: 40, textAlign: 'center', color: '#999' }}>加载中...</div>
                )}
              </>
            )}
          </Card>
        </Col>
      </Row>

      <Drawer
        title={rackDetail ? `机柜 ${rackDetail.rack.name}` : '机柜详情'}
        open={drawerOpen}
        onClose={() => setDrawerOpen(false)}
        width={760}
      >
        {!rackDetail ? (
          <div style={{ padding: 40, textAlign: 'center', color: '#999' }}>加载中...</div>
        ) : (
          <>
            <Row gutter={16}>
              <Col span={6}><Statistic title="U 使用" value={rackDetail.usage.used_u} suffix={`/ ${rackDetail.rack.u_capacity}U`} /></Col>
              <Col span={6}><Statistic title="在线" value={rackDetail.summary.online} valueStyle={{ color: '#3f8600' }} /></Col>
              <Col span={6}><Statistic title="离线" value={rackDetail.summary.offline} valueStyle={{ color: '#cf1322' }} /></Col>
              <Col span={6}>
                <Statistic
                  title="活跃告警"
                  value={rackDetail.summary.active_alerts}
                  valueStyle={{ color: rackDetail.summary.active_alerts ? '#cf1322' : undefined }}
                />
              </Col>
            </Row>

            <Divider />

            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 }}>
              <Space>
                <b>机柜正视图</b>
                <span style={{ color: '#999', fontSize: 12 }}>U1 在底部</span>
              </Space>
              <Space>
                {isAdmin && (
                  <>
                    <Button size="small" icon={<EditOutlined />} onClick={() => {
                      const rack = layout?.racks?.find((x) => x.id === rackDetail.rack.id);
                      if (rack) openEditRack(rack);
                    }}>
                      编辑机柜
                    </Button>
                    {!rackDetail.assets.length && (
                      <Button size="small" danger icon={<DeleteOutlined />} onClick={() => {
                        const rack = layout?.racks?.find((x) => x.id === rackDetail.rack.id);
                        if (rack) deleteRack(rack);
                      }}>
                        删除机柜
                      </Button>
                    )}
                    <Button size="small" type="primary" icon={<PlusOutlined />} onClick={() => openPlacement(1)}>
                      上架设备
                    </Button>
                  </>
                )}
              </Space>
            </div>

            <div
              style={{
                display: 'grid',
                gridTemplateColumns: '48px 1fr',
                gridTemplateRows: `repeat(${rackDetail.rack.u_capacity}, 22px)`,
                gap: 2,
              }}
            >
              {Array.from({ length: rackDetail.rack.u_capacity }, (_, i) => rackDetail.rack.u_capacity - i).map((u) => (
                <React.Fragment key={`slot-${u}`}>
                  <div
                    style={{
                      gridColumn: 1, gridRow: rackDetail.rack.u_capacity - u + 1,
                      fontSize: 11, color: '#999', textAlign: 'right',
                      paddingRight: 6, lineHeight: '22px',
                    }}
                  >
                    {u}U
                  </div>
                  <div
                    style={{
                      gridColumn: 2, gridRow: rackDetail.rack.u_capacity - u + 1,
                      border: '1px dashed #eee', borderRadius: 2, background: '#fafafa',
                      cursor: isAdmin ? 'pointer' : 'default',
                    }}
                    onClick={() => isAdmin && openPlacement(u)}
                  />
                </React.Fragment>
              ))}

              {rackDetail.assets.map((asset) => {
                const st = statusMeta[asset.status] || statusMeta.unknown;
                const topU = (asset.u_start || 1) + (asset.u_height || 1) - 1;
                const rowStart = rackDetail.rack.u_capacity - topU + 1;
                return (
                  <div
                    key={`asset-${asset.id}`}
                    onClick={(e) => { e.stopPropagation(); setAssetModal(asset); }}
                    style={{
                      gridColumn: 2,
                      gridRow: `${rowStart} / span ${asset.u_height || 1}`,
                      zIndex: 2,
                      background: st.bg,
                      border: `1px solid ${st.border}`,
                      borderRadius: 3,
                      padding: '1px 6px',
                      fontSize: 11,
                      cursor: 'pointer',
                      overflow: 'hidden',
                      display: 'flex',
                      alignItems: 'center',
                      gap: 6,
                    }}
                  >
                    <Tag color={st.color} style={{ margin: 0, fontSize: 10, lineHeight: '14px' }}>
                      {st.label}
                    </Tag>
                    <b style={{ whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                      {asset.name}
                    </b>
                    <span style={{ color: '#888' }}>{asset.ip_address}</span>
                    {asset.alerts?.active > 0 && (
                      <Tag color="volcano" style={{ marginLeft: 'auto', fontSize: 10 }}>
                        {asset.alerts.active}
                      </Tag>
                    )}
                  </div>
                );
              })}
            </div>

            <Divider />

            <Table
              size="small"
              rowKey="id"
              dataSource={rackDetail.assets}
              columns={rackColumns}
              pagination={false}
              scroll={{ x: 720 }}
              locale={{ emptyText: '机柜内暂无设备' }}
            />
          </>
        )}
      </Drawer>

      {/* 机房表单 */}
      <Modal
        title={editingRoom ? '编辑机房' : '新建机房'}
        open={roomModalOpen}
        onCancel={() => setRoomModalOpen(false)}
        onOk={submitRoom}
        confirmLoading={submitting}
        forceRender
      >
        <Form form={roomForm} layout="vertical" style={{ marginTop: 12 }}>
          <Form.Item name="org_id" label="所属组织" rules={[{ required: true, message: '请选择组织' }]}>
            <Select
              disabled={!!editingRoom}
              options={organizations.map((o) => ({
                value: o.id,
                label: o.status === 'disabled' ? `${o.name}（已停用）` : o.name,
              }))}
            />
          </Form.Item>
          <Row gutter={12}>
            <Col span={12}>
              <Form.Item name="name" label="机房名称" rules={[{ required: true, message: '请输入机房名称' }]}>
                <Input placeholder="例如：一号机房" />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="code" label="机房编号">
                <Input placeholder="例如：ROOM-01" />
              </Form.Item>
            </Col>
          </Row>
          <Form.Item name="location" label="位置">
            <Input placeholder="例如：A栋3层" />
          </Form.Item>
          <Row gutter={12}>
            <Col span={8}>
              <Form.Item name="rows" label="布局行数" rules={[{ required: true }]}>
                <InputNumber min={1} max={50} style={{ width: '100%' }} />
              </Form.Item>
            </Col>
            <Col span={8}>
              <Form.Item name="cols" label="布局列数" rules={[{ required: true }]}>
                <InputNumber min={1} max={50} style={{ width: '100%' }} />
              </Form.Item>
            </Col>
            <Col span={8}>
              <Form.Item name="status" label="状态">
                <Select options={[
                  { value: 'active', label: '启用' },
                  { value: 'disabled', label: '停用' },
                ]} />
              </Form.Item>
            </Col>
          </Row>
          <Form.Item name="description" label="备注">
            <Input.TextArea rows={2} />
          </Form.Item>
        </Form>
      </Modal>

      {/* 机柜表单 */}
      <Modal
        title={editingRack ? '编辑机柜' : '新建机柜'}
        open={rackModalOpen}
        onCancel={() => setRackModalOpen(false)}
        onOk={submitRack}
        confirmLoading={submitting}
        forceRender
      >
        <Form form={rackForm} layout="vertical" style={{ marginTop: 12 }}>
          <Row gutter={12}>
            <Col span={12}>
              <Form.Item name="name" label="机柜编号" rules={[{ required: true, message: '请输入机柜编号' }]}>
                <Input placeholder="例如：A01" />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="u_capacity" label="总U数" rules={[{ required: true }]}>
                <InputNumber min={1} max={60} style={{ width: '100%' }} />
              </Form.Item>
            </Col>
          </Row>
          <Row gutter={12}>
            <Col span={8}>
              <Form.Item name="row_no" label="行号" rules={[{ required: true }]}>
                <InputNumber min={1} max={selectedRoomObj?.rows || 50} style={{ width: '100%' }} />
              </Form.Item>
            </Col>
            <Col span={8}>
              <Form.Item name="col_no" label="列号" rules={[{ required: true }]}>
                <InputNumber min={1} max={selectedRoomObj?.cols || 50} style={{ width: '100%' }} />
              </Form.Item>
            </Col>
            <Col span={8}>
              <Form.Item name="status" label="状态">
                <Select options={[
                  { value: 'active', label: '正常' },
                  { value: 'maintenance', label: '维护中' },
                  { value: 'disabled', label: '停用' },
                ]} />
              </Form.Item>
            </Col>
          </Row>
          <Row gutter={12}>
            <Col span={8}>
              <Form.Item name="width_mm" label="宽度(mm)">
                <InputNumber min={1} style={{ width: '100%' }} />
              </Form.Item>
            </Col>
            <Col span={8}>
              <Form.Item name="depth_mm" label="深度(mm)">
                <InputNumber min={1} style={{ width: '100%' }} />
              </Form.Item>
            </Col>
            <Col span={8}>
              <Form.Item name="power_capacity_kw" label="额定功率(kW)">
                <InputNumber min={0} step={0.1} style={{ width: '100%' }} />
              </Form.Item>
            </Col>
          </Row>
          <Form.Item name="description" label="备注">
            <Input.TextArea rows={2} />
          </Form.Item>
        </Form>
      </Modal>

      {/* 上架 / 移动 */}
      <Modal
        title={movingAsset ? `移动设备：${movingAsset.name}` : '上架设备'}
        open={placementOpen}
        onCancel={() => setPlacementOpen(false)}
        onOk={submitPlacement}
        confirmLoading={submitting}
        forceRender
      >
        <Form form={placementForm} layout="vertical" style={{ marginTop: 12 }}>
          {!movingAsset && (
            <Form.Item name="asset_id" label="资产" rules={[{ required: true, message: '请选择资产' }]}>
              <Select
                showSearch
                optionFilterProp="label"
                placeholder="选择本组织未上架的资产"
                options={placeableAssets.map((a) => ({
                  value: a.id,
                  label: `${a.name}（${a.ip_address}）`,
                }))}
                notFoundContent="没有可上架资产"
              />
            </Form.Item>
          )}
          <Row gutter={12}>
            <Col span={12}>
              <Form.Item name="u_start" label="起始U" rules={[{ required: true }]}>
                <InputNumber min={1} max={capacity} style={{ width: '100%' }} />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="u_height" label="占用U数" rules={[{ required: true }]}>
                <InputNumber min={1} max={capacity} style={{ width: '100%' }} />
              </Form.Item>
            </Col>
          </Row>
          <div style={{ color: '#888', fontSize: 12 }}>
            U1 在机柜底部；2U 设备会占用起始 U 及其上方一个 U。
          </div>
        </Form>
      </Modal>

      {/* 资产详情 */}
      <Modal
        title={assetModal?.name || '资产详情'}
        open={!!assetModal}
        footer={null}
        onCancel={() => setAssetModal(null)}
        width={560}
      >
        {assetModal && (
          <>
            <Descriptions column={2} size="small" bordered>
              <Descriptions.Item label="IP地址">{assetModal.ip_address}</Descriptions.Item>
              <Descriptions.Item label="类型">{assetTypeLabels[assetModal.asset_type] || assetModal.asset_type}</Descriptions.Item>
              <Descriptions.Item label="状态">
                <Tag color={(statusMeta[assetModal.status] || statusMeta.unknown).color}>
                  {(statusMeta[assetModal.status] || statusMeta.unknown).label}
                </Tag>
              </Descriptions.Item>
              <Descriptions.Item label="U位">
                {assetModal.u_height > 1
                  ? `U${assetModal.u_start}-U${assetModal.u_start + assetModal.u_height - 1}`
                  : `U${assetModal.u_start}`}
              </Descriptions.Item>
              <Descriptions.Item label="CPU">{formatPercent(assetModal.latest?.cpu_percent)}</Descriptions.Item>
              <Descriptions.Item label="内存">{formatPercent(assetModal.latest?.mem_percent)}</Descriptions.Item>
              <Descriptions.Item label="磁盘">{formatPercent(assetModal.latest?.disk_percent)}</Descriptions.Item>
              <Descriptions.Item label="Ping丢包">{formatPercent(assetModal.latest?.ping_loss_pct)}</Descriptions.Item>
              <Descriptions.Item label="活跃告警" span={2}>
                {assetModal.alerts?.active
                  ? <Tag color="volcano">{assetModal.alerts.active} 条（最高 {assetModal.alerts.max_severity || '-'}）</Tag>
                  : '无'}
              </Descriptions.Item>
            </Descriptions>
            <div style={{ marginTop: 12, color: '#999', fontSize: 12 }}>
              指标更新时间：{assetModal.latest?.collected_at || '-'}
            </div>
          </>
        )}
      </Modal>
    </div>
  );
}