FROM python:3.12-slim
WORKDIR /app
RUN groupadd -g 10001 localai && useradd -u 10001 -g 10001 -M -s /usr/sbin/nologin localai
COPY gateway.py entrypoint.py upstream_worker.py model_config.py relay.py relay_response.py test*.py fixtures.json ./
RUN python -m unittest discover -v && chmod -R a-w /app
ENV PYTHONDONTWRITEBYTECODE=1
CMD ["python", "-u", "/app/entrypoint.py"]
