# rdx-parser: PyMuPDF in the network-less sandbox (ADR 0010 release gate, Stage 3 Slice 6).
# Wheels only, hash-checked. Contains our parse.py and nothing else of the backend: no settings,
# no credentials, no database or storage clients.
FROM ghcr.io/astral-sh/uv:0.13.1@sha256:4a1f3666816dafadd20ceb71eac9a7d56d7ef30279f7d64048519ab901ada336 AS uv

FROM python:3.12-slim-bookworm@sha256:935c3c5b12357a7e10caa9c1e6ca5692344d97cf229832ef584be2cec9fc03df
COPY --from=uv /uv /usr/local/bin/uv
COPY requirements.lock /opt/rdx-parser/requirements.lock
RUN uv pip install --system --no-cache --no-deps --only-binary :all: --require-hashes \
        -r /opt/rdx-parser/requirements.lock \
 && uv pip freeze --system > /opt/rdx-parser/packages.txt \
 && rm /usr/local/bin/uv \
 && mkdir -p /work /rdx && chown 65534:65534 /work
COPY parse.py /opt/rdx-parser/parse.py
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOME=/tmp
USER 65534:65534
WORKDIR /work
LABEL org.researchdex.image="rdx-parser"
