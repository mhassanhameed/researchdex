# rdx-base-cpu: the image every CPU experiment runs in (blueprint §9.5, Stage 3).
# Trusted build: wheels only (--only-binary :all:), every file checked against the lock's hashes.
# No experiment code is ever copied into or run in this build (Stage 3 decision 11); bundles are
# mounted read-only at run time.
FROM ghcr.io/astral-sh/uv:0.13.1@sha256:4a1f3666816dafadd20ceb71eac9a7d56d7ef30279f7d64048519ab901ada336 AS uv

FROM python:3.12-slim-bookworm@sha256:935c3c5b12357a7e10caa9c1e6ca5692344d97cf229832ef584be2cec9fc03df
COPY --from=uv /uv /usr/local/bin/uv
COPY requirements.lock /opt/rdx/requirements.lock
COPY dist/ /opt/rdx/dist/
RUN uv pip install --system --no-cache --no-deps --only-binary :all: --require-hashes \
        -r /opt/rdx/requirements.lock \
 && uv pip install --system --no-cache --no-deps --only-binary :all: /opt/rdx/dist/rdx_harness-*.whl \
 && uv pip freeze --system > /opt/rdx/packages.txt \
 && rm /usr/local/bin/uv \
 && mkdir -p /work /data /rdx \
 && chown 65534:65534 /work
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOME=/tmp MPLCONFIGDIR=/tmp
USER 65534:65534
WORKDIR /work
LABEL org.researchdex.image="rdx-base-cpu" org.researchdex.lock="requirements.lock"
CMD ["python", "-I", "-c", "print('rdx-base-cpu: run through a ComputeBackend')"]
