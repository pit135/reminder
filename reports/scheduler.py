import logging
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.interval import IntervalTrigger
from django.core.management import call_command

logger = logging.getLogger(__name__)

def check_deadlines_job():
    try:
        call_command('check_deadlines')
        logger.info("check_deadlines selesai dijalankan.")
    except Exception as e:
        logger.error(f"Error running check_deadlines: {e}")

def clean_notifications_job():
    try:
        call_command('clean_notifications')
        logger.info("clean_notifications selesai dijalankan.")
    except Exception as e:
        logger.error(f"Error running clean_notifications: {e}")

def start():
    from .views import sync_sheets_data
    
    scheduler = BackgroundScheduler()
    scheduler.add_job(
        sync_sheets_data,
        trigger=IntervalTrigger(minutes=5),
        id='sync_sheets_job',
        name='Sinkronisasi data Google Sheets setiap 5 menit',
        replace_existing=True,
    )
    
    # cek deadline otomatis setiap 6 jam
    scheduler.add_job(
        check_deadlines_job,
        trigger=IntervalTrigger(hours=6),
        id='check_deadlines_job',
        name='Cek notifikasi deadline otomatis',
        replace_existing=True,
    )
    
    # bersihkan notifikasi lama yang sudah dibaca setiap 6 jam
    scheduler.add_job(
        clean_notifications_job,
        trigger=IntervalTrigger(hours=6),
        id='clean_notifications_job',
        name='Bersihkan notifikasi lama otomatis',
        replace_existing=True,
    )
    
    scheduler.start()
    logger.info("Scheduler Started: Sheets Sync (5m), Check Deadlines (1h), Clean Notifications (6h)")
