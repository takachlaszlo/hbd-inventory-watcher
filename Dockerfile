FROM mcr.microsoft.com/playwright/python:v1.65.3-noble
RUN python -m pip install --no-cache-dir playwright==1.65.3 \
    && mkdir -p /state && chown pwuser:pwuser /state
WORKDIR /app
COPY watcher.py /app/watcher.py
USER pwuser
ENTRYPOINT ["xvfb-run", "-a", "python", "-u", "/app/watcher.py"]
