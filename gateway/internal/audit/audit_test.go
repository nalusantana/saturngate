package audit

import (
	"encoding/json"
	"io"
	"log/slog"
	"os"
	"strings"
	"testing"
)

// capturar redireciona o stdout durante fn e devolve os eventos emitidos
func capturar(t *testing.T, nivel string, fn func(*Logger)) []map[string]any {
	t.Helper()

	original := os.Stdout
	leitura, escrita, err := os.Pipe()
	if err != nil {
		t.Fatalf("criando pipe: %v", err)
	}
	os.Stdout = escrita
	defer func() { os.Stdout = original }()

	fn(New(nivel))

	if err := escrita.Close(); err != nil {
		t.Fatalf("fechando o pipe: %v", err)
	}
	raw, err := io.ReadAll(leitura)
	if err != nil {
		t.Fatalf("lendo a saída: %v", err)
	}
	leitura.Close()
	os.Stdout = original

	var eventos []map[string]any
	for _, linha := range strings.Split(strings.TrimSpace(string(raw)), "\n") {
		if strings.TrimSpace(linha) == "" {
			continue
		}
		var evento map[string]any
		if err := json.Unmarshal([]byte(linha), &evento); err != nil {
			t.Fatalf("linha de auditoria não é JSON (%q): %v", linha, err)
		}
		eventos = append(eventos, evento)
	}
	return eventos
}

// chaves devolve o conjunto de campos presentes no evento
func chaves(evento map[string]any) map[string]bool {
	out := make(map[string]bool, len(evento))
	for k := range evento {
		out[k] = true
	}
	return out
}

func TestEventoCarregaApenasMetadados(t *testing.T) {
	eventos := capturar(t, "debug", func(l *Logger) {
		l.Log(Event{
			RequestID:    "id-1",
			Decision:     DecisionAllowed,
			Source:       SourceClassifier,
			Reason:       "requisição aprovada",
			Veredito:     "SEGURO",
			Categories:   []string{"SAFE"},
			RiskScore:    0.9,
			Findings:     map[string]int{"CPF": 1},
			NerFindings:  map[string]int{"PERSON": 2},
			ModelVersion: "rules-0.1.0",
			LatencyMs:    12,
		})
	})

	if len(eventos) != 1 {
		t.Fatalf("eventos emitidos = %d, esperado 1", len(eventos))
	}
	evento := eventos[0]

	esperadas := []string{
		"time", "level", "msg", "timestamp", "request_id", "decision", "latency_ms",
		"source", "reason", "veredito", "categories", "risk_score", "pii_findings",
		"ner_findings", "model_version",
	}
	presentes := chaves(evento)
	for _, chave := range esperadas {
		if !presentes[chave] {
			t.Errorf("campo %q ausente no evento: %v", chave, evento)
		}
	}
	if len(presentes) != len(esperadas) {
		t.Errorf("evento com campos além dos previstos: %v", evento)
	}

	if evento["request_id"] != "id-1" {
		t.Errorf("request_id = %v, esperado id-1", evento["request_id"])
	}
	if evento["decision"] != string(DecisionAllowed) {
		t.Errorf("decision = %v, esperado %q", evento["decision"], DecisionAllowed)
	}
	if evento["latency_ms"] != float64(12) {
		t.Errorf("latency_ms = %v, esperado 12", evento["latency_ms"])
	}

	// só contagem por tipo de dado, nunca o valor
	achados, ok := evento["pii_findings"].(map[string]any)
	if !ok || achados["CPF"] != float64(1) {
		t.Errorf("pii_findings = %v, esperado apenas a contagem por tipo", evento["pii_findings"])
	}

	achadosNer, ok := evento["ner_findings"].(map[string]any)
	if !ok || achadosNer["PERSON"] != float64(2) {
		t.Errorf("ner_findings = %v, esperado apenas a contagem por tipo", evento["ner_findings"])
	}
}

func TestMascaraPuladaEntraComoDecisao(t *testing.T) {
	eventos := capturar(t, "debug", func(l *Logger) {
		l.Log(Event{RequestID: "id-1", Decision: DecisionBlocked, MaskingSkipped: true})
	})

	if len(eventos) != 1 {
		t.Fatalf("eventos emitidos = %d, esperado 1", len(eventos))
	}
	if eventos[0]["masking_skipped"] != true {
		t.Errorf("masking_skipped = %v, esperado true", eventos[0]["masking_skipped"])
	}
}

func TestMascaraNaoPuladaNaoAcrescentaCampo(t *testing.T) {
	eventos := capturar(t, "debug", func(l *Logger) {
		l.Log(Event{RequestID: "id-1", Decision: DecisionBlocked})
	})

	if len(eventos) != 1 {
		t.Fatalf("eventos emitidos = %d, esperado 1", len(eventos))
	}
	if _, existe := eventos[0]["masking_skipped"]; existe {
		t.Errorf("masking_skipped não deveria existir quando o mascaramento rodou: %v", eventos[0])
	}
}

func TestCamposVaziosNaoSaoSerializados(t *testing.T) {
	eventos := capturar(t, "debug", func(l *Logger) {
		l.Log(Event{RequestID: "id-1", Decision: DecisionAllowed})
	})

	if len(eventos) != 1 {
		t.Fatalf("eventos emitidos = %d, esperado 1", len(eventos))
	}

	esperadas := []string{"time", "level", "msg", "timestamp", "request_id", "decision", "latency_ms"}
	presentes := chaves(eventos[0])
	if len(presentes) != len(esperadas) {
		t.Errorf("evento mínimo com campos inesperados: %v", eventos[0])
	}
	for _, chave := range esperadas {
		if !presentes[chave] {
			t.Errorf("campo %q ausente no evento: %v", chave, eventos[0])
		}
	}
}

// o bloqueio é o evento que interessa à operação e por isso sai como aviso
func TestNivelDoEventoAcompanhaADecisao(t *testing.T) {
	casos := []struct {
		nome     string
		decisao  Decision
		esperado string
	}{
		{"requisição liberada", DecisionAllowed, "INFO"},
		{"requisição bloqueada", DecisionBlocked, "WARN"},
		{"consulta ao vault", DecisionRead, "INFO"},
	}

	for _, caso := range casos {
		t.Run(caso.nome, func(t *testing.T) {
			eventos := capturar(t, "debug", func(l *Logger) {
				l.Log(Event{RequestID: "id-1", Decision: caso.decisao})
			})
			if len(eventos) != 1 {
				t.Fatalf("eventos emitidos = %d, esperado 1", len(eventos))
			}
			if eventos[0]["level"] != caso.esperado {
				t.Errorf("level = %v, esperado %q", eventos[0]["level"], caso.esperado)
			}
		})
	}
}

func TestNivelDesconhecidoCaiEmInfo(t *testing.T) {
	eventos := capturar(t, "verboso", func(l *Logger) {
		l.Log(Event{RequestID: "id-1", Decision: DecisionAllowed})
	})

	if len(eventos) != 1 {
		t.Fatalf("eventos emitidos = %d, esperado 1", len(eventos))
	}
	if eventos[0]["level"] != "INFO" {
		t.Errorf("level = %v, esperado INFO", eventos[0]["level"])
	}
}

func TestParseLevel(t *testing.T) {
	casos := []struct {
		entrada  string
		esperado slog.Level
	}{
		{"debug", slog.LevelDebug},
		{" DEBUG ", slog.LevelDebug},
		{"info", slog.LevelInfo},
		{"", slog.LevelInfo},
		{"verboso", slog.LevelInfo},
		{"warn", slog.LevelWarn},
		{"warning", slog.LevelWarn},
		{"error", slog.LevelError},
	}

	for _, caso := range casos {
		if got := ParseLevel(caso.entrada); got != caso.esperado {
			t.Errorf("ParseLevel(%q) = %v, esperado %v", caso.entrada, got, caso.esperado)
		}
	}
}
