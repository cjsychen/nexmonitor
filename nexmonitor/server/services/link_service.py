"""
链路状态自动推导服务
当资产在线状态变化时，自动更新该资产关联的所有链路状态
"""


def sync_link_status_for_asset(asset_id, session):
    """
    根据资产的最新状态，重新评估该资产参与的所有链路状态。

    规则：
    - 两端资产都是 online → 链路 online
    - 任一端资产是 offline → 链路 offline
    - 任一端资产是 unknown → 链路 unknown
    """
    from nexmonitor.server.models import NetworkTopology, Asset

    links = session.query(NetworkTopology).filter(
        (NetworkTopology.from_asset_id == asset_id) |
        (NetworkTopology.to_asset_id == asset_id)
    ).all()

    if not links:
        return

    changed = 0
    for link in links:
        from_asset = session.query(Asset).get(link.from_asset_id)
        to_asset = session.query(Asset).get(link.to_asset_id)

        if not from_asset or not to_asset:
            continue

        if from_asset.status == "online" and to_asset.status == "online":
            new_link_status = "online"
        elif from_asset.status == "offline" or to_asset.status == "offline":
            new_link_status = "offline"
        else:
            new_link_status = "unknown"

        if link.status != new_link_status:
            link.status = new_link_status
            changed += 1

    if changed > 0:
        import logging
        logging.getLogger("NexMonitor").info(
            f"链路状态同步: 资产 #{asset_id} 状态变更触发, 更新 {changed}/{len(links)} 条链路"
        )
