FROM node:22-alpine AS maps
WORKDIR /build
COPY package.json package-lock.json ./
RUN npm ci --omit=dev
COPY scripts/build_map.mjs scripts/build_map.mjs
RUN npm run build:map

FROM python:3.13-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PORT=8000
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd -r -m meethalf && chown meethalf /app
COPY --chown=meethalf:meethalf meethalf ./meethalf
COPY --chown=meethalf:meethalf migrations ./migrations
COPY --chown=meethalf:meethalf web ./web
COPY --from=maps --chown=meethalf:meethalf /build/web/assets/vendor ./web/assets/vendor
USER meethalf
EXPOSE 8000
CMD ["sh","-c","exec python -m uvicorn meethalf.app:app --host 0.0.0.0 --port \"$PORT\" --no-access-log"]
