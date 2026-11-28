FROM python:3.12-slim

WORKDIR /action
COPY sweep/ ./sweep/
COPY action/entrypoint.py ./entrypoint.py
RUN pip install --no-cache-dir ./sweep

ENTRYPOINT ["python", "/action/entrypoint.py"]
