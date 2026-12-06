import React, { useState, useEffect, useMemo } from 'react';
import { Row, Col, Card, Statistic, Tag, Space, Typography, Table, Spin, Progress, Badge, Tooltip } from 'antd';
import {
  DesktopOutlined, CloudServerOutlined,
  AlertOutlined, CheckCircleOutlined,
  CloseCircleOutlined, ExclamationCircleOutlined,
  WarningOutlined, ThunderboltOutlined,
  ApartmentOutlined, ClockCircleOutlined,
} from '@ant-design/icons';
import ReactECharts from 'echarts-for-react';
import axios from 'axios';

const { Title, Text } = Typography;

// ---------- 工具函数 ----------
const statusColor = (val, threshold) =>
  val >= threshold ? '#52c41a' : '#ff4d4f';

const scoreColor = (s) =>
  s >= 90 ? '#52c41a' : s >= 70 ? '#faad14' : '#ff4d4f';

// ---------- 统计卡片组件 ----------
function StatCard({ title, value, icon, color, suffix, extra }) {
  return (
    <Card
      hoverable
      style={{ borderRadius: 8, height: '100%' }}
      bodyStyle={{ padding: '20px 24px' }}
    >
      <Statistic
        title={<Text type="secondary">{title}</Text>}
        value={value}
        valueStyle={{ color: color || '#262626', fontSize: 36, fontWeight: 700 }}
        prefix={icon && <span style={{ color, fontSize: 28 }}>{icon}</span>}
        suffix={suffix}
      />
      {extra && (
        <div style={{ marginTop: 8 }}>
          {extra}
        </div>
      )}
    </Card>
  );
}

// ---------- 主组件 ----------
export default function Dashboard() {
  const [overview, setOverview] = useState(null);
  const [factories, setFactories] = useState([]);
  const [loading, setLoading] = useState(true);
  const [now, setNow] = useState(new Date());

  useEffect(() => {
    fetchData();
    const interval = setInterval(fetchData, 15000);
    const clock = setInterval(() => setNow(new Date()), 1000);
    return () => { clearInterval(interval); clearInterval(clock); };
  }, []);

  // 实时事件到达后刷新总览（保留 15s 轮询兜底）
  useEffect(() => {
    const handler = () => fetchData();
    window.addEventListener('nexmonitor:alert', handler);
    window.addEventListener('nexmonitor:asset-status', handler);
    return () => {
      window.removeEventListener('nexmonitor:alert', handler);
      window.removeEventListener('nexmonitor:asset-status', handler);
    };
  }, []);

  const fetchData = async () => {
    try {
      const [overviewRes, factoryRes] = await Promise.all([
        axios.get('/api/v1/dashboard/overview'),
        axios.get('/api/v1/dashboard/factory-stats'),
      ]);
      setOverview(overviewRes.data);
      setFactories(factoryRes.data);
    } catch (e) {
      console.error('Dashboard fetch error:', e);
    } finally {
      setLoading(false);
    }
  };

  // ---------- ECharts 配置 ----------
  const healthPieOption = useMemo(() => ({
    tooltip: {
      trigger: 'item',
      backgroundColor: 'rgba(0,0,0,0.75)',
      borderColor: 'transparent',
      textStyle: { color: '#fff' },
    },
    legend: {
      bottom: 8,
      itemWidth: 10,
      itemHeight: 10,
      textStyle: { fontSize: 12 },
    },
    series: [{
      name: '资产状态',
      type: 'pie',
      radius: ['58%', '80%'],
      center: ['50%', '48%'],
      avoidLabelOverlap: false,
      itemStyle: {
        borderRadius: 4,
        borderColor: '#fff',
        borderWidth: 2,
      },
      label: {
        show: true,
        position: 'center',
        formatter: () => `{name|在线率}\n{val|${overview?.assets?.online_rate || 0}%}`,
        rich: {
          name: { fontSize: 13, color: '#8c8c8c', lineHeight: 22 },
          val: { fontSize: 32, fontWeight: 700, color: '#262626', lineHeight: 40 },
        },
      },
      emphasis: { scale: true, scaleSize: 6 },
      data: [
        { value: overview?.assets?.online || 0, name: '在线', itemStyle: { color: '#52c41a' } },
        { value: overview?.assets?.offline || 0, name: '离线', itemStyle: { color: '#ff4d4f' } },
        { value: overview?.assets?.unknown || 0, name: '未知', itemStyle: { color: '#bfbfbf' } },
      ],
    }],
  }), [overview]);

  const agentGaugeOption = useMemo(() => {
    const total = overview?.agents?.total || 0;
    const online = overview?.agents?.online || 0;
    const percent = total > 0 ? Math.round((online / total) * 100) : 0;
    return {
      series: [{
        type: 'gauge',
        startAngle: 210,
        endAngle: -30,
        center: ['50%', '55%'],
        radius: '85%',
        min: 0,
        max: total,
        splitNumber: 5,
        axisLine: {
          show: true,
          lineStyle: {
            width: 16,
            color: [
              [percent / 100, '#52c41a'],
              [1, '#f0f0f0'],
            ],
          },
        },
        pointer: {
          icon: 'path://M12.8,0.7l12,40.1H0.7L12.8,0.7z',
          length: '60%',
          width: 8,
          offsetCenter: [0, '-10%'],
          itemStyle: { color: 'auto' },
        },
        axisTick: { distance: -16, length: 3, lineStyle: { color: '#bfbfbf', width: 1 } },
        splitLine: { distance: -22, length: 12, lineStyle: { color: '#bfbfbf', width: 2 } },
        axisLabel: { distance: 20, fontSize: 11, color: '#8c8c8c' },
        anchor: {
          show: true,
          showAbove: true,
          size: 18,
          itemStyle: { borderWidth: 2, borderColor: '#b3d8ff' },
        },
        title: {
          show: true,
          offsetCenter: [0, '75%'],
          fontSize: 13,
          color: '#8c8c8c',
        },
        detail: {
          valueAnimation: true,
          fontSize: 28,
          fontWeight: 700,
          offsetCenter: [0, '45%'],
          formatter: '{value}',
          color: percent >= 80 ? '#52c41a' : '#ff4d4f',
        },
        data: [{ value: online, name: 'Agent 在线' }],
      }],
    };
  }, [overview]);

  // ---------- 告警柱状图 ----------
  const alertBarOption = useMemo(() => {
    const triggered = overview?.alerts?.triggered || 0;
    const acknowledged = overview?.alerts?.acknowledged || 0;
    const resolvedToday = overview?.alerts?.resolved_today || 0;
    const todayTotal = overview?.alerts?.today_total || 0;
    return {
      tooltip: { trigger: 'axis' },
      grid: { left: 40, right: 20, top: 30, bottom: 30 },
      xAxis: {
        type: 'category',
        data: ['已触发', '已确认', '今日已恢复', '今日新增'],
        axisLine: { lineStyle: { color: '#d9d9d9' } },
        axisLabel: { color: '#595959', fontSize: 11 },
      },
      yAxis: {
        type: 'value',
        minInterval: 1,
        splitLine: { lineStyle: { color: '#f0f0f0' } },
        axisLabel: { color: '#8c8c8c', fontSize: 11 },
      },
      series: [{
        type: 'bar',
        barWidth: 28,
        itemStyle: { borderRadius: [4, 4, 0, 0] },
        data: [
          { value: triggered, itemStyle: { color: '#ff4d4f' } },
          { value: acknowledged, itemStyle: { color: '#1677ff' } },
          { value: resolvedToday, itemStyle: { color: '#52c41a' } },
          { value: todayTotal, itemStyle: { color: '#8c8c8c' } },
        ],
      }],
    };
  }, [overview]);

  // ---------- 工厂表格列 ----------
  const factoryColumns = [
    {
      title: '工厂', dataIndex: 'name', key: 'name', width: 180,
      render: (text, record) => (
        <Space>
          <ApartmentOutlined style={{ color: '#1677ff' }} />
          <Text strong>{text}</Text>
          {record.asset_count > 0 && (
            <Tag color={scoreColor(record.health_score)}>{record.health_score}分</Tag>
          )}
        </Space>
      ),
    },
    { title: '设备总数', dataIndex: 'asset_count', key: 'asset_count', align: 'center', width: 90 },
    {
      title: '在线', dataIndex: 'online_count', key: 'online_count', align: 'center', width: 80,
      render: (val) => <Badge status="success" text={val} />,
    },
    {
      title: '离线', dataIndex: 'offline_count', key: 'offline_count', align: 'center', width: 80,
      render: (val) => val > 0
        ? <Badge status="error" text={<Text type="danger">{val}</Text>} />
        : <Text type="secondary">0</Text>,
    },
    {
      title: '在线率', key: 'online_rate', align: 'center', width: 120,
      render: (_, record) => {
        const rate = record.asset_count > 0
          ? Math.round((record.online_count / record.asset_count) * 100)
          : 0;
        return (
          <Progress
            percent={rate}
            size="small"
            strokeColor={scoreColor(rate)}
            format={(p) => `${p}%`}
            style={{ marginBottom: 0 }}
          />
        );
      },
    },
    {
      title: '活跃告警', dataIndex: 'active_alerts', key: 'active_alerts', align: 'center', width: 100,
      render: (val, record) => val > 0 ? (
        <Space size={4}>
          {record.critical_alerts > 0 && <Badge count={record.critical_alerts} size="small" overflowCount={99} />}
          {val === 0 && <Text type="secondary">无</Text>}
        </Space>
      ) : <Text type="secondary">无</Text>,
    },
    {
      title: '健康度', dataIndex: 'health_score', key: 'health_score', align: 'center', width: 100,
      render: (val) => (
        <Progress
          type="circle"
          percent={val}
          size={36}
          strokeColor={scoreColor(val)}
          strokeWidth={8}
        />
      ),
    },
  ];

  // ---------- 加载态 ----------
  if (loading) {
    return (
      <div style={{ display: 'flex', justifyContent: 'center', alignItems: 'center', height: 400 }}>
        <Spin size="large" tip="加载监控数据中..." />
      </div>
    );
  }

  const assets = overview?.assets || {};
  const agents = overview?.agents || {};
  const alerts = overview?.alerts || {};

  return (
    <div className="dashboard">
      {/* ────────── 页头 ────────── */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 24 }}>
        <div>
          <Title level={4} style={{ margin: 0 }}>监控总览</Title>
          <Text type="secondary" style={{ fontSize: 13 }}>
            <ClockCircleOutlined style={{ marginRight: 4 }} />
            数据更新时间：{now.toLocaleTimeString('zh-CN', { hour12: false, timeZone: 'Asia/Shanghai' })}
            &nbsp;&nbsp;自动刷新间隔：15秒
          </Text>
        </div>
        <Space>
          <Tag color="processing" icon={<CloudServerOutlined />}>
            Agent {agents.online || 0}/{agents.total || 0} 在线
          </Tag>
        </Space>
      </div>

      {/* ────────── 第一行：核心指标卡片 ────────── */}
      <Row gutter={[16, 16]} style={{ marginBottom: 16 }}>
        <Col xs={24} sm={12} lg={6}>
          <StatCard
            title="资产总数"
            value={assets.total || 0}
            icon={<DesktopOutlined />}
            color="#1677ff"
            extra={
              <div style={{ display: 'flex', gap: 12 }}>
                <Text type="secondary" style={{ fontSize: 12 }}>
                  监控中 <Text strong style={{ color: '#52c41a' }}>{assets.online || 0}</Text> 台
                </Text>
                <Text type="secondary" style={{ fontSize: 12 }}>
                  离线 <Text strong style={{ color: '#ff4d4f' }}>{assets.offline || 0}</Text> 台
                </Text>
              </div>
            }
          />
        </Col>
        <Col xs={24} sm={12} lg={6}>
          <StatCard
            title="在线率"
            value={assets.online_rate || 0}
            icon={<CheckCircleOutlined />}
            color="#52c41a"
            suffix="%"
            extra={
              <Progress
                percent={assets.online_rate || 0}
                size="small"
                strokeColor="#52c41a"
                showInfo={false}
              />
            }
          />
        </Col>
        <Col xs={24} sm={12} lg={6}>
          <StatCard
            title="离线设备"
            value={assets.offline || 0}
            icon={<CloseCircleOutlined />}
            color="#ff4d4f"
            suffix={
              assets.total > 0
                ? <Text style={{ fontSize: 16, color: '#8c8c8c' }}>/ {assets.total}</Text>
                : null
            }
          />
        </Col>
        <Col xs={24} sm={12} lg={6}>
          <StatCard
            title="活跃告警"
            value={alerts.total_active || 0}
            icon={<AlertOutlined />}
            color={alerts.total_active > 0 ? '#ff4d4f' : '#52c41a'}
            extra={
              alerts.total_active > 0 ? (
                <Space size={4}>
                  {alerts.critical > 0 && (
                    <Tag color="red" style={{ margin: 0 }}>
                      <ThunderboltOutlined /> 严重 {alerts.critical}
                    </Tag>
                  )}
                  {alerts.warning > 0 && (
                    <Tag color="orange" style={{ margin: 0 }}>
                      <WarningOutlined /> 警告 {alerts.warning}
                    </Tag>
                  )}
                </Space>
              ) : (
                <Tag color="success" style={{ margin: 0 }}>系统运行正常</Tag>
              )
            }
          />
        </Col>
      </Row>

      {/* ────────── 第二行：图表区 ────────── */}
      <Row gutter={[16, 16]} style={{ marginBottom: 16 }}>
        {/* 资产分布饼图 */}
        <Col xs={24} lg={8}>
          <Card title="资产状态分布" style={{ borderRadius: 8, height: '100%' }}>
            <ReactECharts option={healthPieOption} style={{ height: 240 }} />
            <Row gutter={16} style={{ textAlign: 'center', marginTop: -10 }}>
              <Col span={8}>
                <Text style={{ fontSize: 22, fontWeight: 700, color: '#52c41a' }}>{assets.online || 0}</Text>
                <br /><Text type="secondary" style={{ fontSize: 12 }}>在线</Text>
              </Col>
              <Col span={8}>
                <Text style={{ fontSize: 22, fontWeight: 700, color: '#ff4d4f' }}>{assets.offline || 0}</Text>
                <br /><Text type="secondary" style={{ fontSize: 12 }}>离线</Text>
              </Col>
              <Col span={8}>
                <Text style={{ fontSize: 22, fontWeight: 700, color: '#bfbfbf' }}>{assets.unknown || 0}</Text>
                <br /><Text type="secondary" style={{ fontSize: 12 }}>未知</Text>
              </Col>
            </Row>
          </Card>
        </Col>

        {/* Agent 仪表盘 */}
        <Col xs={24} lg={8}>
          <Card title="Agent 运行状态" style={{ borderRadius: 8, height: '100%' }}>
            <ReactECharts option={agentGaugeOption} style={{ height: 240 }} />
            <Row gutter={16} style={{ textAlign: 'center', marginTop: -10 }}>
              <Col span={8}>
                <Text style={{ fontSize: 22, fontWeight: 700, color: '#1677ff' }}>{agents.total || 0}</Text>
                <br /><Text type="secondary" style={{ fontSize: 12 }}>总数</Text>
              </Col>
              <Col span={8}>
                <Text style={{ fontSize: 22, fontWeight: 700, color: '#52c41a' }}>{agents.online || 0}</Text>
                <br /><Text type="secondary" style={{ fontSize: 12 }}>在线</Text>
              </Col>
              <Col span={8}>
                <Text style={{ fontSize: 22, fontWeight: 700, color: '#ff4d4f' }}>{agents.offline || 0}</Text>
                <br /><Text type="secondary" style={{ fontSize: 12 }}>离线</Text>
              </Col>
            </Row>
          </Card>
        </Col>

        {/* 告警柱状图 */}
        <Col xs={24} lg={8}>
          <Card title="告警统计" style={{ borderRadius: 8, height: '100%' }}>
            <ReactECharts option={alertBarOption} style={{ height: 240 }} />
            <Row gutter={16} style={{ textAlign: 'center', marginTop: -10 }}>
              <Col span={8}>
                <Text style={{ fontSize: 22, fontWeight: 700, color: '#ff4d4f' }}>{alerts.critical || 0}</Text>
                <br /><Text type="secondary" style={{ fontSize: 12 }}>严重</Text>
              </Col>
              <Col span={8}>
                <Text style={{ fontSize: 22, fontWeight: 700, color: '#faad14' }}>{alerts.warning || 0}</Text>
                <br /><Text type="secondary" style={{ fontSize: 12 }}>警告</Text>
              </Col>
              <Col span={8}>
                <Text style={{ fontSize: 22, fontWeight: 700, color: '#52c41a' }}>{alerts.total_active || 0}</Text>
                <br /><Text type="secondary" style={{ fontSize: 12 }}>活跃</Text>
              </Col>
            </Row>
          </Card>
        </Col>
      </Row>

      {/* ────────── 第三行：工厂健康状态表格 ────────── */}
      <Card
        title={
          <Space>
            <ApartmentOutlined style={{ color: '#1677ff' }} />
            <span>各工厂健康状态</span>
          </Space>
        }
        extra={
          <Text type="secondary" style={{ fontSize: 12 }}>
            共 {factories.length} 个工厂
          </Text>
        }
        style={{ borderRadius: 8 }}
      >
        <Table
          dataSource={factories}
          columns={factoryColumns}
          rowKey="org_id"
          pagination={false}
          size="middle"
          locale={{ emptyText: '暂无工厂数据' }}
        />
      </Card>
    </div>
  );
}
