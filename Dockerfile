FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
WORKDIR /app

# Only package public pages and the Python backend; never copy .env,
# local SQLite data, .git, or setup documents into the public image.
COPY server.py index-v2.html driver-v2.html ./
CMD ["python", "server.py"]
