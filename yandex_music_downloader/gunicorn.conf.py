"""Gunicorn configuration for the Home Assistant add-on."""
bind = "0.0.0.0:8099"

# Keep one process: app state, task progress and stop requests are in memory.
workers = 1
worker_class = "gthread"
threads = 4
timeout = 120
graceful_timeout = 30
keepalive = 5
accesslog = "-"
errorlog = "-"
loglevel = "info"


def post_worker_init(worker):
    # Start scheduled jobs in the worker, not the Gunicorn master process.
    import app as addon_app
    addon_app.start_background_workers()
