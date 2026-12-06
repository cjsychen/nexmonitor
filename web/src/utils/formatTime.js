/**
 * 时间格式化工具
 *
 * 后端输出北京时间 isoformat 字符串，可能带时区后缀：
 *   - "2026-06-04T17:00:28"          (naive, 即北京时间)
 *   - "2026-06-04T17:00:28.123456"   (naive + 微秒)
 *   - "2026-06-08T23:15:00+08:00"    (zone-aware, 北京时间)
 * 为避免浏览器 new Date() 解析偏移，这里直接从字符串提取年/月/日/时/分/秒。
 */

/** 匹配 isoformat 时间字符串中的日期时间部分（兼容带/不带时区后缀） */
const _RE = /^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2}):(\d{2})(?:\.\d+)?(?:[+-]\d{2}:\d{2}|Z)?$/;

function _parseParts(v) {
  if (!v) return null;
  const m = String(v).trim().match(_RE);
  return m ? { y: m[1], M: m[2], d: m[3], H: m[4], m: m[5], S: m[6] } : null;
}

/**
 * 格式化时间为北京时间字符串
 * @param {string|Date|null|undefined} v - 后端返回的 isoformat 时间字符串
 * @returns {string} 如 "2026/6/4 17:00:28"
 */
export function formatTime(v) {
  const p = _parseParts(v);
  if (!p) return '-';
  // 去掉月份/日期前导零，更符合中文习惯
  return `${p.y}/${parseInt(p.M)}/${parseInt(p.d)} ${p.H}:${p.m}:${p.S}`;
}

/**
 * 格式化日期为北京时间字符串（不含时分秒）
 * @returns {string} 如 "2026/6/4"
 */
export function formatDate(v) {
  const p = _parseParts(v);
  if (!p) return '-';
  return `${p.y}/${parseInt(p.M)}/${parseInt(p.d)}`;
}
