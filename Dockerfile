FROM python:3.12.16-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64

ENV PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONDONTWRITEBYTECODE=1

ARG GIT_DEBIAN_VERSION=1:2.39.5-0+deb12u3

RUN apt-get update \
    && apt-get install -y --no-install-recommends "git=${GIT_DEBIAN_VERSION}" \
    && rm -rf /var/lib/apt/lists/* \
    && git config --system --add safe.directory /github/workspace

WORKDIR /action
COPY sweep/ ./sweep/
COPY action/entrypoint.py ./entrypoint.py
RUN python -m pip install --no-cache-dir ./sweep

ENTRYPOINT ["python", "/action/entrypoint.py"]
