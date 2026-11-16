// package config carrega e valida a configuração do gateway de segurança a partir de variáveis de ambiente.
// os padrões estão documentados no .env.example.
package config

import (
	"fmt"
	"os"
	"strconv"
	"strings"
	"time"
)

// define a postura do gateway quando o Motor de Análise está indisponível
type FailMode string

const (
	// FailClosed bloqueia a requisição que não pôde ser analisada. É o padrão.
	FailClosed FailMode = "closed"
	// FailOpen libera a requisição mascarada por Regex, sem análise profunda.
	FailOpen FailMode = "open"
)

// maskstyle define como as tags de ofuscação são renderizadas
type MaskStyle string

const (
	// maskgeneric usa uma tag única para todo tipo de dado: [Dado Oculto]
	MaskGeneric MaskStyle = "generic"
	// masktyped identifica o tipo e o índice da ocorrência: [CPF_1], [EMAIL_2]
	MaskTyped MaskStyle = "typed"
)

// config é a configuração efetiva do serviço
type Config struct {
	Port               string
	AnalyzerURL        string
	LLMURL             string
	LLMPath            string
	FailMode           FailMode
	MaskStyle          MaskStyle
	RedactSystem       bool
	ContextMaxMessages int
	LogLevel           string
	VaultTTL           time.Duration
	VaultMaxEntries    int
	// VaultAPIKey protege a rota do RF09; vazia deixa a rota aberta
	VaultAPIKey string
	// AnalyzerMaxInflight limita as requisições simultâneas ao Motor de Análise; 0 desliga o limite
	AnalyzerMaxInflight int
	// AdmissionTimeout é quanto uma requisição espera por uma vaga antes de ser recusada
	AdmissionTimeout time.Duration
	AnalyzerTimeout  time.Duration
	LLMTimeout       time.Duration
	ReadTimeout      time.Duration
	WriteTimeout     time.Duration
}

// Load lê a configuração do ambiente e valida os valores de política
func Load() (Config, error) {
	cfg := Config{
		Port:                env("GATEWAY_PORT", "8080"),
		AnalyzerURL:         strings.TrimRight(env("ANALYZER_URL", "http://localhost:8000"), "/"),
		LLMURL:              strings.TrimRight(env("LLM_URL", "http://localhost:9000"), "/"),
		LLMPath:             env("LLM_PATH", "/v1/chat/completions"),
		FailMode:            FailMode(strings.ToLower(env("FAIL_MODE", string(FailClosed)))),
		MaskStyle:           MaskStyle(strings.ToLower(env("MASK_STYLE", string(MaskGeneric)))),
		RedactSystem:        envBool("REDACT_SYSTEM", false),
		ContextMaxMessages:  envInt("CONTEXT_MAX_MESSAGES", 20),
		LogLevel:            strings.ToLower(env("LOG_LEVEL", "info")),
		VaultTTL:            envDuration("VAULT_TTL", 5*time.Minute),
		VaultMaxEntries:     envInt("VAULT_MAX_ENTRIES", 10000),
		VaultAPIKey:         env("VAULT_API_KEY", ""),
		AnalyzerMaxInflight: envInt("ANALYZER_MAX_INFLIGHT", 32),
		AdmissionTimeout:    envDuration("ADMISSION_TIMEOUT", 250*time.Millisecond),
		AnalyzerTimeout:     envDuration("ANALYZER_TIMEOUT", 5*time.Second),
		LLMTimeout:          envDuration("LLM_TIMEOUT", 60*time.Second),
		ReadTimeout:         envDuration("HTTP_READ_TIMEOUT", 15*time.Second),
		WriteTimeout:        envDuration("HTTP_WRITE_TIMEOUT", 90*time.Second),
	}

	switch cfg.FailMode {
	case FailClosed, FailOpen:
	default:
		return cfg, fmt.Errorf("FAIL_MODE inválido: %q (use %q ou %q)", cfg.FailMode, FailClosed, FailOpen)
	}

	switch cfg.MaskStyle {
	case MaskGeneric, MaskTyped:
	default:
		return cfg, fmt.Errorf("MASK_STYLE inválido: %q (use %q ou %q)", cfg.MaskStyle, MaskGeneric, MaskTyped)
	}

	if cfg.AnalyzerURL == "" {
		return cfg, fmt.Errorf("ANALYZER_URL é obrigatório")
	}
	if cfg.LLMURL == "" {
		return cfg, fmt.Errorf("LLM_URL é obrigatório")
	}
	if cfg.VaultTTL <= 0 {
		return cfg, fmt.Errorf("VAULT_TTL deve ser positivo")
	}
	if cfg.VaultMaxEntries <= 0 {
		return cfg, fmt.Errorf("VAULT_MAX_ENTRIES deve ser positivo")
	}
	if cfg.ContextMaxMessages <= 0 {
		return cfg, fmt.Errorf("CONTEXT_MAX_MESSAGES deve ser positivo")
	}
	if cfg.AnalyzerMaxInflight < 0 {
		return cfg, fmt.Errorf("ANALYZER_MAX_INFLIGHT não pode ser negativo (0 desliga o limite)")
	}
	if cfg.AdmissionTimeout < 0 {
		return cfg, fmt.Errorf("ADMISSION_TIMEOUT não pode ser negativo")
	}

	return cfg, nil
}

// devolve a variável de ambiente, ou o padrão quando ela está ausente ou vazia
func env(key, fallback string) string {
	if v, ok := os.LookupEnv(key); ok && strings.TrimSpace(v) != "" {
		return strings.TrimSpace(v)
	}
	return fallback
}

// envDuration lê uma duração no formato do time.ParseDuration
// valor ausente ou inválido cai no padrão
func envDuration(key string, fallback time.Duration) time.Duration {
	v, ok := os.LookupEnv(key)
	if !ok || strings.TrimSpace(v) == "" {
		return fallback
	}
	d, err := time.ParseDuration(strings.TrimSpace(v))
	if err != nil {
		return fallback
	}
	return d
}

// envInt lê um inteiro do ambiente
// valor ausente ou ilegível cai no padrão; o valor lido ainda passa pela validação do Load
func envInt(key string, fallback int) int {
	v, ok := os.LookupEnv(key)
	if !ok || strings.TrimSpace(v) == "" {
		return fallback
	}
	n, err := strconv.Atoi(strings.TrimSpace(v))
	if err != nil {
		return fallback
	}
	return n
}

// envBool lê um booleano do ambiente; valor ausente ou ilegível cai no padrão
func envBool(key string, fallback bool) bool {
	v, ok := os.LookupEnv(key)
	if !ok || strings.TrimSpace(v) == "" {
		return fallback
	}
	parsed, err := strconv.ParseBool(strings.TrimSpace(v))
	if err != nil {
		return fallback
	}
	return parsed
}
