from apscheduler.schedulers.background import BackgroundScheduler
from app.database import SessionLocal

from app.services.downsample_service import downsample_minute, downsample_hour
from app.services.retention_service import cleanup_raw_data
def start_scheduler():

    scheduler = BackgroundScheduler()

    scheduler.add_job(run_downsample_minute, "interval", minutes=1)
    scheduler.add_job(run_downsample_hour, "interval", hours=1)
    scheduler.add_job(run_cleanup, "interval", hours=12)

    scheduler.start()


def run_downsample_minute():
    db = SessionLocal()
    try:
        downsample_minute(db)
    finally:
        db.close()


def run_downsample_hour():
    db = SessionLocal()
    try:
        downsample_hour(db)
    finally:
        db.close()


def run_cleanup():
    db = SessionLocal()
    try:
        cleanup_raw_data(db)
    finally:
        db.close()