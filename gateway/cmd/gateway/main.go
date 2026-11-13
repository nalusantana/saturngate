// command gateway é o ponto de entrada do gateway
//
// o processo monta as dependências da camada HTTP e sobe o servidor.
// aplicando os requisitos: controle de tráfego HTTP e mascaramento inicial por regex, orquestração dos guardrails e bloqueio do que for inseguro
// vault dos prompts higienizados e auditoria.
package main

import (
	"context"
	"errors"
	"log/slog"
	"net/http"
	"os"
	"os/signal"
	"syscall"
	"time"

	"github.com/nalusantana/saturngate/gateway/internal/analyzer"
	"github.com/nalusantana/saturngate/gateway/internal/audit"
	"github.com/nalusantana/saturngate/gateway/internal/config"
	"github.com/nalusantana/saturngate/gateway/internal/httpapi"
	"github.com/nalusantana/saturngate/gateway/internal/llm"
	"github.com/nalusantana/saturngate/gateway/internal/sanitize"
	"github.com/nalusantana/saturngate/gateway/internal/vault"
)

func main() {
	if err := run(); err != nil {
		slog.Error("falha ao iniciar o Gateway de Segurança", slog.String("erro", err.Error()))
		os.Exit(1)
	}
}

func run() error {
	cfg, err := config.Load()
	if err != nil {
		return err
	}

	log := slog.New(slog.NewJSONHandler(os.Stdout, &slog.HandlerOptions{Level: audit.ParseLevel(cfg.LogLevel)}))
	auditor := audit.New(cfg.LogLevel)

	masker := sanitize.New(string(cfg.MaskStyle))

	v := vault.New(cfg.VaultTTL, cfg.VaultMaxEntries)
	defer v.Close()

	analyzerClient := analyzer.NewHTTPClient(cfg.AnalyzerURL, cfg.AnalyzerTimeout)
	llmClient := llm.New(cfg.LLMURL, cfg.LLMPath, cfg.LLMTimeout)

	server := httpapi.New(cfg, masker, v, analyzerClient, llmClient, auditor, log)

	httpServer := &http.Server{
		Addr:         ":" + cfg.Port,
		Handler:      server.Handler(),
		ReadTimeout:  cfg.ReadTimeout,
		WriteTimeout: cfg.WriteTimeout,
		IdleTimeout:  60 * time.Second,
	}

	log.Info("Gateway de Segurança iniciado",
		slog.String("porta", cfg.Port),
		slog.String("motor_de_analise", cfg.AnalyzerURL),
		slog.String("llm", llmClient.Target()),
		slog.String("fail_mode", string(cfg.FailMode)),
		slog.String("mask_style", string(cfg.MaskStyle)),
		slog.Duration("vault_ttl", cfg.VaultTTL),
		slog.Int("vault_max_entries", cfg.VaultMaxEntries),
		slog.Bool("vault_protegido", cfg.VaultAPIKey != ""),
	)

	errCh := make(chan error, 1)
	go func() {
		if err := httpServer.ListenAndServe(); err != nil && !errors.Is(err, http.ErrServerClosed) {
			errCh <- err
		}
	}()

	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()

	select {
	case err := <-errCh:
		return err
	case <-ctx.Done():
		log.Info("sinal de encerramento recebido, drenando conexões")
	}

	// encerramento limitado a 10s, para não reter o processo indefinidamente.
	shutdownCtx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel()

	if err := httpServer.Shutdown(shutdownCtx); err != nil {
		return err
	}
	log.Info("Gateway de Segurança encerrado")
	return nil
}
