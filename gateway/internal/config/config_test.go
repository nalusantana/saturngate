package config

import (
	"strings"
	"testing"
	"time"
)

// limpa as variáveis de política para que o padrão do projeto apareça
func limparPoliticas(t *testing.T) {
	t.Helper()

	for _, chave := range []string{
		"FAIL_MODE",
		"MASK_STYLE",
		"REDACT_SYSTEM",
		"CONTEXT_MAX_MESSAGES",
		"VAULT_TTL",
		"VAULT_MAX_ENTRIES",
		"ANALYZER_MAX_INFLIGHT",
		"ADMISSION_TIMEOUT",
	} {
		t.Setenv(chave, "")
	}
}

func TestLoadAplicaPadroesDePolitica(t *testing.T) {
	limparPoliticas(t)

	cfg, err := Load()
	if err != nil {
		t.Fatalf("Load devolveu erro: %v", err)
	}

	if cfg.FailMode != FailClosed {
		t.Errorf("FailMode = %q, esperado %q", cfg.FailMode, FailClosed)
	}
	if cfg.MaskStyle != MaskGeneric {
		t.Errorf("MaskStyle = %q, esperado %q", cfg.MaskStyle, MaskGeneric)
	}
	if cfg.VaultTTL != 5*time.Minute {
		t.Errorf("VaultTTL = %v, esperado 5m", cfg.VaultTTL)
	}
	if cfg.VaultMaxEntries != 10000 {
		t.Errorf("VaultMaxEntries = %d, esperado 10000", cfg.VaultMaxEntries)
	}
	if cfg.RedactSystem {
		t.Errorf("RedactSystem = true, esperado false")
	}
	if cfg.ContextMaxMessages != 20 {
		t.Errorf("ContextMaxMessages = %d, esperado 20", cfg.ContextMaxMessages)
	}
	if cfg.AnalyzerMaxInflight != 32 {
		t.Errorf("AnalyzerMaxInflight = %d, esperado 32", cfg.AnalyzerMaxInflight)
	}
	if cfg.AdmissionTimeout != 250*time.Millisecond {
		t.Errorf("AdmissionTimeout = %v, esperado 250ms", cfg.AdmissionTimeout)
	}
}

func TestLoadLeValoresDoAmbiente(t *testing.T) {
	t.Setenv("GATEWAY_PORT", "9090")
	t.Setenv("ANALYZER_URL", "http://motor:8000/")
	t.Setenv("LLM_URL", "http://llm:9000/")
	t.Setenv("FAIL_MODE", "OPEN")
	t.Setenv("MASK_STYLE", "TYPED")
	t.Setenv("REDACT_SYSTEM", "true")
	t.Setenv("CONTEXT_MAX_MESSAGES", "5")
	t.Setenv("VAULT_MAX_ENTRIES", "7")
	t.Setenv("ANALYZER_MAX_INFLIGHT", "8")
	t.Setenv("ADMISSION_TIMEOUT", "120ms")

	cfg, err := Load()
	if err != nil {
		t.Fatalf("Load devolveu erro: %v", err)
	}

	if cfg.Port != "9090" {
		t.Errorf("Port = %q, esperado 9090", cfg.Port)
	}
	if cfg.AnalyzerURL != "http://motor:8000" {
		t.Errorf("AnalyzerURL = %q, esperado sem a barra final", cfg.AnalyzerURL)
	}
	if cfg.LLMURL != "http://llm:9000" {
		t.Errorf("LLMURL = %q, esperado sem a barra final", cfg.LLMURL)
	}
	if cfg.FailMode != FailOpen {
		t.Errorf("FailMode = %q, esperado %q", cfg.FailMode, FailOpen)
	}
	if cfg.MaskStyle != MaskTyped {
		t.Errorf("MaskStyle = %q, esperado %q", cfg.MaskStyle, MaskTyped)
	}
	if cfg.VaultMaxEntries != 7 {
		t.Errorf("VaultMaxEntries = %d, esperado 7", cfg.VaultMaxEntries)
	}
	if !cfg.RedactSystem {
		t.Errorf("RedactSystem = false, esperado true")
	}
	if cfg.ContextMaxMessages != 5 {
		t.Errorf("ContextMaxMessages = %d, esperado 5", cfg.ContextMaxMessages)
	}
	if cfg.AnalyzerMaxInflight != 8 {
		t.Errorf("AnalyzerMaxInflight = %d, esperado 8", cfg.AnalyzerMaxInflight)
	}
	if cfg.AdmissionTimeout != 120*time.Millisecond {
		t.Errorf("AdmissionTimeout = %v, esperado 120ms", cfg.AdmissionTimeout)
	}
}

// valor inválido em política é erro de configuração e derruba o startup
func TestLoadRejeitaPoliticasInvalidas(t *testing.T) {
	casos := []struct {
		nome     string
		chave    string
		valor    string
		esperado string
	}{
		{"fail_mode desconhecido", "FAIL_MODE", "talvez", "FAIL_MODE"},
		{"mask_style desconhecido", "MASK_STYLE", "parcial", "MASK_STYLE"},
		{"vault_ttl zerado", "VAULT_TTL", "0s", "VAULT_TTL"},
		{"vault_ttl negativo", "VAULT_TTL", "-1m", "VAULT_TTL"},
		{"vault_max_entries zerado", "VAULT_MAX_ENTRIES", "0", "VAULT_MAX_ENTRIES"},
		{"vault_max_entries negativo", "VAULT_MAX_ENTRIES", "-5", "VAULT_MAX_ENTRIES"},
		{"context_max_messages zerado", "CONTEXT_MAX_MESSAGES", "0", "CONTEXT_MAX_MESSAGES"},
		{"context_max_messages negativo", "CONTEXT_MAX_MESSAGES", "-2", "CONTEXT_MAX_MESSAGES"},
		{"analyzer_max_inflight negativo", "ANALYZER_MAX_INFLIGHT", "-1", "ANALYZER_MAX_INFLIGHT"},
		{"admission_timeout negativo", "ADMISSION_TIMEOUT", "-50ms", "ADMISSION_TIMEOUT"},
	}

	for _, caso := range casos {
		t.Run(caso.nome, func(t *testing.T) {
			limparPoliticas(t)
			t.Setenv(caso.chave, caso.valor)

			_, err := Load()
			if err == nil {
				t.Fatalf("%s = %q deveria ser recusado", caso.chave, caso.valor)
			}
			if !strings.Contains(err.Error(), caso.esperado) {
				t.Errorf("erro = %q, esperado mencionar %q", err.Error(), caso.esperado)
			}
		})
	}
}

// duração e número ilegíveis caem no padrão, em vez de derrubar o serviço
func TestLoadToleraValoresIlegiveis(t *testing.T) {
	limparPoliticas(t)
	t.Setenv("VAULT_TTL", "cinco minutos")
	t.Setenv("VAULT_MAX_ENTRIES", "dez mil")
	t.Setenv("REDACT_SYSTEM", "talvez")
	t.Setenv("CONTEXT_MAX_MESSAGES", "muitas")

	cfg, err := Load()
	if err != nil {
		t.Fatalf("Load devolveu erro: %v", err)
	}

	if cfg.VaultTTL != 5*time.Minute {
		t.Errorf("VaultTTL = %v, esperado o padrão 5m", cfg.VaultTTL)
	}
	if cfg.VaultMaxEntries != 10000 {
		t.Errorf("VaultMaxEntries = %d, esperado o padrão 10000", cfg.VaultMaxEntries)
	}
	if cfg.RedactSystem {
		t.Errorf("RedactSystem = true, esperado o padrão false")
	}
	if cfg.ContextMaxMessages != 20 {
		t.Errorf("ContextMaxMessages = %d, esperado o padrão 20", cfg.ContextMaxMessages)
	}
}
