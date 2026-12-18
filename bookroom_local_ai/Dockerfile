# This image is NOT authorised to start. The entrypoint has an unconditional hold.
# A publisher-verified, architecture-appropriate digest must be provided at build time.
ARG PYTHON_BASE_DIGEST
FROM python@sha256:${PYTHON_BASE_DIGEST}
WORKDIR /app
RUN groupadd -g 10001 localai && useradd -u 10001 -g 10001 -M -s /usr/sbin/nologin localai
COPY gateway.py entrypoint.py upstream_worker.py model_config.py relay.py relay_response.py ./
RUN python -m compileall -q /app && chmod -R a-w /app
ENV PYTHONDONTWRITEBYTECODE=1
CMD ["python", "-u", "/app/entrypoint.py"]
