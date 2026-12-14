"""Gunicorn reads this file by itself. It runs Django in production, like PM2 in cluster mode for a Node app."""

import os

bind = f"0.0.0.0:{os.environ.get('PORT', '8000')}"

# Each worker is a process with its own memory. Threads inside it take turns, which suits requests that mostly wait for the
# database. 2 x 4 means 8 requests at a time, and at most 8 database connections.
workers = int(os.environ.get("GUNICORN_WORKERS", "2"))
threads = 4

accesslog = "-"  # To the console, where Docker and the host collect it.
