"""
网络拓扑 API
"""
from flask import Blueprint, request, jsonify
from sqlalchemy.orm import Session
from nexmonitor.server.models import get_session_factory, NetworkTopology, Asset, Organization
from nexmonitor.server.api.auth import login_required, role_required

topology_bp = Blueprint("topology", __name__)


def _get_session() -> Session:
    return get_session_factory()()


@topology_bp.route("/links", methods=["GET"])
@login_required
def list_links():
    """获取网络链路"""
    session = _get_session()
    try:
        org_id = request.args.get("org_id")
        q = session.query(NetworkTopology)
        if org_id:
            # 过滤指定组织的资产相关的链路
            subq = session.query(Asset.id).filter(Asset.org_id == int(org_id)).subquery()
            q = q.filter(
                NetworkTopology.from_asset_id.in_(subq) | NetworkTopology.to_asset_id.in_(subq)
            )

        links = q.all()
        result = []
        for l in links:
            from_a = session.query(Asset).filter(Asset.id == l.from_asset_id).first()
            to_a = session.query(Asset).filter(Asset.id == l.to_asset_id).first()
            result.append({
                "id": l.id,
                "from": {"id": l.from_asset_id, "name": from_a.name if from_a else "",
                          "status": from_a.status if from_a else "unknown"},
                "to": {"id": l.to_asset_id, "name": to_a.name if to_a else "",
                        "status": to_a.status if to_a else "unknown"},
                "link_type": l.link_type, "bandwidth_mbps": l.bandwidth_mbps,
                "label": l.label, "status": l.status,
            })
        return jsonify(result)
    finally:
        session.close()


@topology_bp.route("/links", methods=["POST"])
@login_required
@role_required("admin", "operator")
def create_link():
    """创建链路"""
    session = _get_session()
    try:
        data = request.get_json()
        link = NetworkTopology(
            from_asset_id=data["from_asset_id"], to_asset_id=data["to_asset_id"],
            link_type=data.get("link_type", "ethernet"),
            bandwidth_mbps=data.get("bandwidth_mbps"),
            label=data.get("label"), status=data.get("status", "unknown"),
        )
        session.add(link)
        session.commit()
        return jsonify({"message": "链路创建成功", "link_id": link.id}), 201
    except Exception as e:
        session.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        session.close()


@topology_bp.route("/links/<int:link_id>", methods=["PUT"])
@login_required
@role_required("admin", "operator")
def update_link(link_id):
    """更新链路"""
    session = _get_session()
    try:
        link = session.query(NetworkTopology).filter(NetworkTopology.id == link_id).first()
        if not link:
            return jsonify({"error": "链路不存在"}), 404
        data = request.get_json()
        for field in ["from_asset_id", "to_asset_id", "link_type", "bandwidth_mbps", "label", "status"]:
            if field in data:
                setattr(link, field, data[field])
        session.commit()
        return jsonify({"message": "更新成功"})
    except Exception as e:
        session.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        session.close()


@topology_bp.route("/links/<int:link_id>", methods=["DELETE"])
@login_required
@role_required("admin", "operator")
def delete_link(link_id):
    """删除链路"""
    session = _get_session()
    try:
        link = session.query(NetworkTopology).filter(NetworkTopology.id == link_id).first()
        if not link:
            return jsonify({"error": "链路不存在"}), 404
        session.delete(link)
        session.commit()
        return jsonify({"message": "删除成功"})
    except Exception as e:
        session.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        session.close()


@topology_bp.route("/nodes", methods=["GET"])
@login_required
def get_topology_nodes():
    """获取拓扑中的所有节点（资产）及连线"""
    session = _get_session()
    try:
        org_id = request.args.get("org_id")
        if org_id:
            org_ids = _collect_descendant_org_ids(session, org_id)
        else:
            org_ids = None

        q = session.query(Asset)
        if org_ids:
            q = q.filter(Asset.org_id.in_(org_ids))

        nodes = []
        for a in q.all():
            nodes.append({
                "id": a.id, "name": a.name, "ip_address": a.ip_address,
                "asset_type": a.asset_type, "status": a.status,
                "org_id": a.org_id, "location": a.location,
            })

        # 获取链路
        link_query = session.query(NetworkTopology)
        if org_ids:
            subq = session.query(Asset.id).filter(Asset.org_id.in_(org_ids)).subquery()
            link_query = link_query.filter(
                NetworkTopology.from_asset_id.in_(subq) | NetworkTopology.to_asset_id.in_(subq)
            )

        edges = []
        for l in link_query.all():
            edges.append({
                "id": l.id, "from": l.from_asset_id, "to": l.to_asset_id,
                "link_type": l.link_type, "bandwidth_mbps": l.bandwidth_mbps,
                "label": l.label, "status": l.status,
            })

        return jsonify({"nodes": nodes, "edges": edges})
    finally:
        session.close()


def _collect_descendant_org_ids(session, org_id):
    """递归收集指定组织及其所有下级组织的 ID"""
    ids = {int(org_id)}
    children = session.query(Organization.id).filter(Organization.parent_id == int(org_id)).all()
    for (child_id,) in children:
        ids.update(_collect_descendant_org_ids(session, child_id))
    return ids
