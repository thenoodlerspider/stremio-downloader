#!/usr/bin/env bash
set -euo pipefail

command -v docker >/dev/null 2>&1 || { echo "docker not found"; exit 1; }
docker compose version >/dev/null 2>&1 || { echo "docker compose plugin not found"; exit 1; }
command -v openssl >/dev/null 2>&1 || { echo "openssl not found"; exit 1; }

INSTALL_DIR="${INSTALL_DIR:-$HOME/stremio-addons}"
mkdir -p "$INSTALL_DIR"/{data/aiostreams,data/aiometadata,data/aiometadata-redis}
cd "$INSTALL_DIR"

LAN_IP=$(hostname -I 2>/dev/null | awk '{print $1}')
LAN_IP="${LAN_IP:-<your-server-lan-ip>}"

prompt() {
  local q="$1" a
  read -r -p "$q: " a
  echo "$a"
}

TMDB_API_KEY=$(prompt "TMDB API key")
RPDB_API_KEY=$(prompt "RPDB API key (optional)")
TVDB_API_KEY=$(prompt "TVDB API key (optional)")
FANART_API_KEY=$(prompt "Fanart.tv API key (optional)")
MDBLIST_API_KEY=$(prompt "MDBList API key (optional)")

if [ -f .env.aiostreams ] && grep -q '^SECRET_KEY=[0-9a-f]\{64\}' .env.aiostreams; then
  SECRET_KEY=$(grep '^SECRET_KEY=' .env.aiostreams | cut -d= -f2)
else
  SECRET_KEY=$(openssl rand -hex 32)
fi

cat > .env.aiostreams <<EOF
BASE_URL=http://localhost:3000
SECRET_KEY=${SECRET_KEY}
LOG_LEVEL=info
EOF

cat > .env.aiometadata <<EOF
HOST_NAME=http://localhost:3232
REDIS_URL=redis://aiometadata_redis:6379
DATABASE_URI=sqlite:///app/addon/data/addon.db
TMDB_API_KEY=${TMDB_API_KEY}
RPDB_API_KEY=${RPDB_API_KEY}
TVDB_API_KEY=${TVDB_API_KEY}
FANART_API_KEY=${FANART_API_KEY}
MDBLIST_API_KEY=${MDBLIST_API_KEY}
EOF

cat > docker-compose.yml <<'EOF'
name: stremio-addons

networks:
  addons-net:
    driver: bridge

services:
  aiostreams:
    image: ghcr.io/viren070/aiostreams:latest
    container_name: aiostreams
    restart: unless-stopped
    ports:
      - "3000:3000"
    env_file:
      - .env.aiostreams
    volumes:
      - ./data/aiostreams:/app/data
    networks:
      - addons-net
    healthcheck:
      test: ["CMD", "wget", "-qO-", "http://127.0.0.1:3000/"]
      interval: 30s
      timeout: 10s
      retries: 3
      start_period: 20s
    deploy:
      resources:
        limits:
          cpus: "1.0"
          memory: 512M
        reservations:
          memory: 128M
    labels:
      - "com.centurylinklabs.watchtower.enable=true"

  aiometadata:
    image: ghcr.io/cedya77/aiometadata:latest
    container_name: aiometadata
    restart: unless-stopped
    init: true
    ports:
      - "3232:3232"
    env_file:
      - .env.aiometadata
    volumes:
      - ./data/aiometadata:/app/addon/data
    networks:
      - addons-net
    depends_on:
      aiometadata_redis:
        condition: service_healthy
    healthcheck:
      test: ["CMD", "wget", "--no-verbose", "--tries=1", "--spider", "http://127.0.0.1:3232/health"]
      interval: 30s
      timeout: 10s
      retries: 3
      start_period: 40s
    deploy:
      resources:
        limits:
          cpus: "1.0"
          memory: 512M
        reservations:
          memory: 128M
    labels:
      - "com.centurylinklabs.watchtower.enable=true"

  aiometadata_redis:
    image: redis:7-alpine
    container_name: aiometadata_redis
    restart: unless-stopped
    command: redis-server --appendonly yes --save 3600 1
    volumes:
      - ./data/aiometadata-redis:/data
    networks:
      - addons-net
    healthcheck:
      test: ["CMD", "redis-cli", "ping"]
      interval: 10s
      timeout: 5s
      retries: 5
    deploy:
      resources:
        limits:
          cpus: "0.5"
          memory: 256M

  watchtower:
    image: containrrr/watchtower:latest
    container_name: watchtower
    restart: unless-stopped
    volumes:
      - /var/run/docker.sock:/var/run/docker.sock
    command: --interval 86400 --label-enable --cleanup
    environment:
      - WATCHTOWER_LABEL_ENABLE=true
      - WATCHTOWER_CLEANUP=true
EOF

docker compose pull -q
docker compose up -d

echo "Deployed to: $INSTALL_DIR"
echo " AIOStreams configure page:   http://localhost:3000/stremio/configure"
echo " AIOMetadata configure page:  http://localhost:3232/configure"
echo " From other devices on your LAN, try:"
echo "   http://${LAN_IP}:3000/stremio/configure"
echo "   http://${LAN_IP}:3232/configure"
echo " (Stremio installs on the SAME machine work over plain HTTP. From"
echo "  OTHER devices, some Stremio clients will warn or refuse a non-HTTPS"
echo "  addon)"
echo " Backup reminder: your SECRET_KEY lives in .env.aiostreams."
echo " Going further (multi-device / remote HTTPS access):"
echo "   Add a reverse proxy (Caddy) with a real domain in front of both"
echo "   ports so every device gets a proper https:// manifest URL."
