# app/services/seq_stats_service.py
from sqlalchemy.orm import Session
from app.models.device_stats import DeviceStats
from sqlalchemy.sql import func

def update_seq_stats(db: Session, device_id: int, seq: int | None):
    if seq is None:
        return

    stats = db.query(DeviceStats).filter(DeviceStats.device_id == device_id).first()
    if not stats:
        stats = DeviceStats(
            device_id=device_id,
            last_seq=seq,
            total_packets=1,
            missing_packets=0,
            duplicate_packets=0
        )
        db.add(stats)
        return

    if seq <= stats.last_seq:
        stats.duplicate_packets += 1
    else:
        missing = seq - stats.last_seq - 1
        if missing > 0:
            stats.missing_packets += missing
        stats.last_seq = seq

    stats.total_packets += 1
    # stats.updated_at = func.now()
    