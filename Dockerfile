FROM python:3.11-slim

WORKDIR /app

RUN apt-get update && apt-get install -y \
    nodejs \
    npm \
    chromium \
    chromium-driver \
    && rm -rf /var/lib/apt/lists/*

ENV PLAYWRIGHT_BROWSERS_PATH=/ms-playwright
RUN playwright install chromium --with-deps

COPY pyproject.toml ./
RUN pip install --no-cache-dir -e .

COPY . .

RUN cd baileys-bot && npm install --production

EXPOSE 8000 8501

CMD ["leadprospector", "run", "--continuous"]