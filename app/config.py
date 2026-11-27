import os

SERVICE_NAME = "Uvicorn Load Testing Lab"
VERSION = "1.0.0"
INSTANCE_ID = os.getenv("INSTANCE_ID", "uvicorn-1")
MAX_ECHO_BYTES = 64 * 1024
