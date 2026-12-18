FROM node:22-slim AS build
WORKDIR /app
# Optional corporate root CA(s) for a TLS-inspecting proxy (compose context "corp_ca" = deploy/ca).
COPY --from=corp_ca . /tmp/corp-ca/
RUN cat /tmp/corp-ca/*.crt > /usr/local/share/corp-ca.pem 2>/dev/null; true
ENV NODE_EXTRA_CA_CERTS=/usr/local/share/corp-ca.pem
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
# Rewrites to the API are baked in at build time.
ARG BACKEND_URL=http://api:8000
ENV BACKEND_URL=$BACKEND_URL NEXT_TELEMETRY_DISABLED=1
RUN npm run build

FROM node:22-slim
WORKDIR /app
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 PORT=3000 HOSTNAME=0.0.0.0
COPY --from=build /app/.next/standalone ./
COPY --from=build /app/.next/static ./.next/static
COPY --from=build /app/public ./public
USER node
EXPOSE 3000
CMD ["node", "server.js"]
