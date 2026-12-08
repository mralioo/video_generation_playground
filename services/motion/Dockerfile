FROM mcr.microsoft.com/playwright:v1.65.2-noble
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg fonts-dejavu-core fonts-noto-color-emoji \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /srv
COPY contracts/schema /srv/contracts/schema
COPY packages/studio_js /srv/packages/studio_js
COPY services/motion/package.json /srv/services/motion/package.json
RUN cd /srv/services/motion && npm install --omit=dev --install-links
COPY services/motion/src /srv/services/motion/src
WORKDIR /srv/services/motion
ENV STUDIO_DATA_DIR=/data CONTRACTS_DIR=/srv/contracts/schema PORT=8000 NODE_ENV=production
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s CMD node -e "fetch('http://localhost:8000/health').then(r=>process.exit(r.ok?0:1)).catch(()=>process.exit(1))"
CMD ["node", "src/server.mjs"]
