FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY retention.py addressbook.py app.py router.py smsapi_adapter.py forwarding.py mailer.py gui.py serve.py inbox.html ./
COPY assets ./assets
RUN mkdir -p /data && chown 65534:65534 /data
ENV DATA_DIR=/data
USER 65534:65534
EXPOSE 37841 38473
CMD ["python", "serve.py"]
