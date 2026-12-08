# glibc base: the OpenWorker Rust runtime ships for glibc Linux x64/arm64 only (no Alpine)
FROM node:24-bookworm-slim
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates libssl3 && rm -rf /var/lib/apt/lists/*
WORKDIR /srv
COPY contracts/schema /srv/contracts/schema
COPY packages/studio_js /srv/packages/studio_js
COPY services/agents/package.json services/agents/package-lock.json* /srv/services/agents/
RUN cd /srv/services/agents && npm install --omit=dev --install-links
COPY services/agents/src /srv/services/agents/src
WORKDIR /srv/services/agents
# state lives in a sub-folder: OpenWorker rejects sessions when its state dir is a volume root
RUN mkdir -p /state/openworker && chown -R node:node /state
USER node
ENV CONTRACTS_DIR=/srv/contracts/schema OPENWORKER_STATE_DIR=/state/openworker PORT=8000 NODE_ENV=production
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s CMD node -e "fetch('http://localhost:8000/health').then(r=>process.exit(r.ok?0:1)).catch(()=>process.exit(1))"
CMD ["node", "src/server.mjs"]
