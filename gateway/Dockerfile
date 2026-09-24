# --- estágio de build ---
FROM golang:1.24-alpine AS build

WORKDIR /src

# o gateway usa apenas a biblioteca padrão do Go, sem dependências externas: o
# build é reprodutível e não exige acesso à rede além da imagem base.
COPY go.mod ./
RUN go mod download

COPY . .

RUN CGO_ENABLED=0 GOOS=linux go build -trimpath -ldflags="-s -w" -o /out/gateway ./cmd/gateway

# --- estágio de execução ---
FROM alpine:3.21

# o processo roda como usuário sem privilégios
RUN adduser -D -H -u 10001 saturngate

COPY --from=build /out/gateway /usr/local/bin/gateway

USER saturngate
EXPOSE 8080

HEALTHCHECK --interval=10s --timeout=3s --start-period=5s --retries=3 \
  CMD wget -qO- "http://127.0.0.1:${GATEWAY_PORT:-8080}/health" >/dev/null 2>&1 || exit 1

ENTRYPOINT ["/usr/local/bin/gateway"]
