import sys
from django.apps import AppConfig

class ReportsConfig(AppConfig):
    name = 'reports'

    def ready(self):
        if 'runserver' in sys.argv:
            import os
            if os.environ.get('RUN_MAIN', None) == 'true':
                from . import scheduler
                scheduler.start()
