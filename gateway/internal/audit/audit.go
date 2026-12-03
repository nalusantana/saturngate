// package audit registra o log de segurança
//
// o evento carrega apenas metadados: contagens, categorias, identificadores, latências
// o prompt, o texto higienizado e o valor de um dado sensível não entram no log, razão pela qual o tipo event não possui campo de conteúdo
package audit

import (
	"context"
	"io"
	"log/slog"
	"os"
	"strings"
	"time"
)

// decision é o desfecho registrado para uma requisição
type Decision string

const (
	// DecisionAllowed indica requisição aprovada e encaminhada ao LLM
	DecisionAllowed Decision = "ALLOW"
	// DecisionBlocked indica requisição barrada
	DecisionBlocked Decision = "BLOCK"
	// DecisionRead indica consulta ao vault
	DecisionRead Decision = "READ"
)

// source identifica a etapa que determinou o desfecho
const (
	// SourcePII indica mascaramento ou bloqueio por dados pessoais
	SourcePII = "pii"
	// SourceClassifier indica decisão do classificador de segurança
	SourceClassifier = "classifier"
	// SourceAnalyzerUnavailable indica falha de comunicação com o motor de análise
	SourceAnalyzerUnavailable = "analyzer_unavailable"
	// SourceLLMError indica falha ao encaminhar a requisição aprovada
	SourceLLMError = "llm_error"
	// SourceContextLimit indica requisição barrada por excesso de contexto
	SourceContextLimit = "context_limit"
	// SourceAdmission indica requisição recusada por falta de vaga no Motor de Análise
	SourceAdmission = "admission"
	// SourceVault indica consulta ao prompt higienizado
	SourceVault = "vault"
)

// event é um registro de auditoria
// todos os campos são metadados
type Event struct {
	RequestID   string
	Decision    Decision
	Source      string
	Reason      string
	Veredito    string
	Categories  []string
	RiskScore   float64
	Findings    map[string]int
	NerFindings map[string]int
	// MaskingSkipped marca que o mascaramento contextual foi pulado por decisão
	// (bloqueio com MASK_ON_BLOCK=false), não que a análise não encontrou PII
	MaskingSkipped bool
	ModelVersion   string
	LatencyMs      int64
}

// emite eventos de segurança em JSON no stdout, formato adequado a ambientes conteinerizados
type Logger struct {
	l *slog.Logger
}

// new cria o logger de auditoria no nível informado
func New(level string) *Logger {
	return NewWithWriter(level, os.Stdout)
}

// NewWithWriter cria o logger de auditoria com um destino explícito.
// Usado pelos testes para capturar os eventos sem tocar no stdout.
func NewWithWriter(level string, w io.Writer) *Logger {
	handler := slog.NewJSONHandler(w, &slog.HandlerOptions{
		Level: ParseLevel(level),
	})
	return &Logger{l: slog.New(handler)}
}

// log emite um evento de auditoria
func (a *Logger) Log(e Event) {
	attrs := []slog.Attr{
		slog.String("timestamp", time.Now().UTC().Format(time.RFC3339Nano)),
		slog.String("request_id", e.RequestID),
		slog.String("decision", string(e.Decision)),
		slog.Int64("latency_ms", e.LatencyMs),
	}

	if e.Source != "" {
		attrs = append(attrs, slog.String("source", e.Source))
	}
	if e.Reason != "" {
		attrs = append(attrs, slog.String("reason", e.Reason))
	}
	if e.Veredito != "" {
		attrs = append(attrs, slog.String("veredito", e.Veredito))
	}
	if len(e.Categories) > 0 {
		attrs = append(attrs, slog.Any("categories", e.Categories))
	}
	if e.RiskScore > 0 {
		attrs = append(attrs, slog.Float64("risk_score", e.RiskScore))
	}
	if len(e.Findings) > 0 {
		attrs = append(attrs, slog.Any("pii_findings", e.Findings))
	}
	if len(e.NerFindings) > 0 {
		attrs = append(attrs, slog.Any("ner_findings", e.NerFindings))
	}
	// só a decisão de pular entra no log; falso é o caso normal e não acrescenta campo
	if e.MaskingSkipped {
		attrs = append(attrs, slog.Bool("masking_skipped", true))
	}
	if e.ModelVersion != "" {
		attrs = append(attrs, slog.String("model_version", e.ModelVersion))
	}

	//bloqueio é registrado em nível de aviso: é o evento que interessa operação e a análise posterior dos logs
	level := slog.LevelInfo
	if e.Decision == DecisionBlocked {
		level = slog.LevelWarn
	}

	a.l.LogAttrs(context.Background(), level, "security_event", attrs...)
}

// converte o nome do nível em slog.Level
// valor desconhecido cai em Info
func ParseLevel(level string) slog.Level {
	switch strings.ToLower(strings.TrimSpace(level)) {
	case "debug":
		return slog.LevelDebug
	case "warn", "warning":
		return slog.LevelWarn
	case "error":
		return slog.LevelError
	default:
		return slog.LevelInfo
	}
}
