// expõe a API HTTP do gateway de segurança
//
//	POST /v1/chat/completions -> (Aplicação Cliente)
//	GET  /v1/sanitized/{request_id} -> (Desenvolvedor)
//	GET  /health -> infraestrutura
//
// o fluxo de uma requisição segue o diagrama de sequência: mascaramento por regex, consulta ao Motor de Análise, bloqueio quando o veredito é
// INSEGURO ou encaminhamento do prompt higienizado ao LLM
package httpapi

import (
	"context"
	"crypto/rand"
	"crypto/subtle"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"log/slog"
	"net/http"
	"strings"
	"time"

	"github.com/nalusantana/saturngate/gateway/internal/analyzer"
	"github.com/nalusantana/saturngate/gateway/internal/audit"
	"github.com/nalusantana/saturngate/gateway/internal/config"
	"github.com/nalusantana/saturngate/gateway/internal/llm"
	"github.com/nalusantana/saturngate/gateway/internal/sanitize"
	"github.com/nalusantana/saturngate/gateway/internal/vault"
)

const (
	// HeaderRequestID correlaciona a requisição com a consulta
	HeaderRequestID = "X-SaturnGate-Request-Id"

	// HeaderVaultAPIKey autentica a consulta do RF09 quando VAULT_API_KEY está definida
	HeaderVaultAPIKey = "X-API-Key"

	// LocaleDefault é o idioma informado ao Motor de Análise
	LocaleDefault = "pt-BR"

	// VereditoNaoAvaliado marca a requisição liberada sem análise profunda, o que só ocorre com FAIL_MODE=open
	VereditoNaoAvaliado = "NAO_AVALIADO"

	// maxBodyBytes limita o corpo aceito, evitando consumo de memória por payload abusivo
	maxBodyBytes = 1 << 20 // 1 MiB

	// HeaderRetryAfter informa em quanto tempo o cliente pode tentar de novo após uma recusa
	HeaderRetryAfter = "Retry-After"

	// retryAfterSegundos é o valor sugerido ao cliente recusado por falta de capacidade
	retryAfterSegundos = "1"
)

// server concentra as dependências do gateway de segurança
type Server struct {
	cfg      config.Config
	masker   *sanitize.Masker
	vault    *vault.Vault
	analyzer analyzer.Analyzer
	llm      *llm.Client
	audit    *audit.Logger
	log      *slog.Logger
	// vagas é o semáforo que limita as requisições simultâneas ao Motor de Análise.
	// nil significa sem limite (ANALYZER_MAX_INFLIGHT=0)
	vagas chan struct{}
}

// monta o servidor HTTP
func New(
	cfg config.Config,
	masker *sanitize.Masker,
	v *vault.Vault,
	a analyzer.Analyzer,
	l *llm.Client,
	au *audit.Logger,
	log *slog.Logger,
) *Server {
	var vagas chan struct{}
	if cfg.AnalyzerMaxInflight > 0 {
		vagas = make(chan struct{}, cfg.AnalyzerMaxInflight)
	}

	return &Server{
		cfg:      cfg,
		masker:   masker,
		vault:    v,
		analyzer: a,
		llm:      l,
		audit:    au,
		log:      log,
		vagas:    vagas,
	}
}

// handler devolve o roteador com as rotas do gateway
func (s *Server) Handler() http.Handler {
	mux := http.NewServeMux()
	mux.HandleFunc("GET /health", s.handleHealth)
	mux.HandleFunc("POST /v1/chat/completions", s.handleChatCompletions)
	mux.HandleFunc("GET /v1/sanitized/{request_id}", s.handleGetSanitized)
	return s.withRecover(mux)
}

func (s *Server) handleHealth(w http.ResponseWriter, _ *http.Request) {
	s.writeJSON(w, http.StatusOK, map[string]any{
		"status":                "ok",
		"service":               "saturngate-gateway",
		"fail_mode":             string(s.cfg.FailMode),
		"mask_style":            string(s.cfg.MaskStyle),
		"analyzer_max_inflight": s.cfg.AnalyzerMaxInflight,
		"admission_timeout_ms":  s.cfg.AdmissionTimeout.Milliseconds(),
	})
}

// handleChatCompletions implementa o fluxo completo de guardrails
func (s *Server) handleChatCompletions(w http.ResponseWriter, r *http.Request) {
	start := time.Now()
	requestID := newRequestID()
	w.Header().Set(HeaderRequestID, requestID)

	body, err := io.ReadAll(io.LimitReader(r.Body, maxBodyBytes))
	if err != nil {
		s.writeError(w, http.StatusBadRequest, requestID, "corpo da requisição ilegível")
		return
	}

	var payload map[string]any
	if err := json.Unmarshal(body, &payload); err != nil {
		s.writeError(w, http.StatusBadRequest, requestID, "corpo da requisição não é um JSON válido")
		return
	}

	messages, err := extractMessages(payload)
	if err != nil {
		s.writeError(w, http.StatusBadRequest, requestID, err.Error())
		return
	}

	// o mascaramento por regex ocorre antes da consulta ao Motor de Análise, que não recebe o dado cru
	findings := map[string]int{}
	targetIdx := targetMessageIndex(messages)

	for i := range messages {
		content, ok := messages[i]["content"].(string)
		if !ok {
			continue
		}
		res := s.masker.Mask(content)
		messages[i]["content"] = res.Text
		for _, f := range res.Findings {
			findings[string(f.EntityType)] += f.Count
		}
	}

	if targetIdx < 0 {
		s.writeError(w, http.StatusBadRequest, requestID, "nenhuma mensagem com conteúdo textual foi encontrada")
		return
	}

	prompt, _ := messages[targetIdx]["content"].(string)

	contextMessages := collectContextMessages(messages, targetIdx, s.cfg.RedactSystem)
	if len(contextMessages) > s.cfg.ContextMaxMessages {
		s.audit.Log(audit.Event{
			RequestID: requestID,
			Decision:  audit.DecisionBlocked,
			Source:    audit.SourceContextLimit,
			Reason: fmt.Sprintf(
				"contexto com %d mensagens excede o limite de %d",
				len(contextMessages),
				s.cfg.ContextMaxMessages,
			),
			Findings:  findings,
			LatencyMs: time.Since(start).Milliseconds(),
		})
		s.writeError(
			w,
			http.StatusBadRequest,
			requestID,
			fmt.Sprintf("contexto excede o limite de %d mensagens", s.cfg.ContextMaxMessages),
		)
		return
	}

	contextTexts := make([]string, len(contextMessages))
	for i, contextMessage := range contextMessages {
		contextTexts[i] = contextMessage.text
	}

	liberarVaga, admitido := s.adquirirVaga(r.Context())
	if !admitido {
		// recusa explícita: nada é encaminhado sem análise, mesmo em FAIL_MODE=open
		s.audit.Log(audit.Event{
			RequestID: requestID,
			Decision:  audit.DecisionBlocked,
			Source:    audit.SourceAdmission,
			Reason: fmt.Sprintf(
				"capacidade do Motor de Análise esgotada (%d simultâneas, espera de %s)",
				s.cfg.AnalyzerMaxInflight,
				s.cfg.AdmissionTimeout,
			),
			Findings:  findings,
			LatencyMs: time.Since(start).Milliseconds(),
		})
		w.Header().Set(HeaderRetryAfter, retryAfterSegundos)
		s.writeJSON(w, http.StatusTooManyRequests, map[string]any{
			"error":         "capacidade do Motor de Análise esgotada; tente novamente em instantes",
			"request_id":    requestID,
			"retry_after_s": 1,
		})
		return
	}

	resp, err := s.analyze(r.Context(), requestID, prompt, findings, contextTexts)
	liberarVaga()
	// a contagem só é consumida no ramo aprovado, onde cada contexto é substituído
	// pelo texto higienizado. No bloqueio o Motor devolve as listas vazias de
	// propósito (D13) e o LLM não é acionado, então não há o que validar.
	if err == nil && resp.Seguro() && len(resp.ContextTextsHigienizadas) != len(contextTexts) {
		err = fmt.Errorf(
			"Motor de Análise devolveu %d textos de contexto higienizados, esperado %d",
			len(resp.ContextTextsHigienizadas),
			len(contextTexts),
		)
	}
	if err != nil {
		s.log.Warn("falha na consulta ao Motor de Análise",
			slog.String("request_id", requestID),
			slog.String("erro", err.Error()),
		)

		if s.cfg.FailMode == config.FailClosed {
			s.audit.Log(audit.Event{
				RequestID: requestID,
				Decision:  audit.DecisionBlocked,
				Source:    audit.SourceAnalyzerUnavailable,
				Reason:    "Motor de Análise indisponível com FAIL_MODE=closed",
				Findings:  findings,
				LatencyMs: time.Since(start).Milliseconds(),
			})
			s.writeError(w, http.StatusServiceUnavailable, requestID,
				"não foi possível analisar a requisição e a política de falha é fechada")
			return
		}

		// FAIL_MODE=open: segue com o texto mascarado por regex, registrando o risco
		payload["messages"] = messages
		s.forwardApproved(w, r, approvedRequest{
			payload:      payload,
			targetIdx:    targetIdx,
			requestID:    requestID,
			findings:     findings,
			start:        start,
			source:       audit.SourceAnalyzerUnavailable,
			reason:       "requisição liberada sem análise profunda (FAIL_MODE=open)",
			veredito:     VereditoNaoAvaliado,
			finalPrompt:  prompt,
			categories:   nil,
			riskScore:    0,
			modelVersion: "",
		})
		return
	}

	// bloqueio com o motivo detalhado devolvido pelo classificador
	if !resp.Seguro() {
		s.audit.Log(audit.Event{
			RequestID:      requestID,
			Decision:       audit.DecisionBlocked,
			Source:         audit.SourceClassifier,
			Reason:         resp.Motivo,
			Veredito:       resp.Veredito,
			Categories:     resp.CategoryIDs(),
			RiskScore:      resp.RiskScore,
			Findings:       findings,
			NerFindings:    toNerFindings(resp.NerFindings),
			MaskingSkipped: resp.MaskingSkipped,
			ModelVersion:   resp.ModelVersion,
			LatencyMs:      time.Since(start).Milliseconds(),
		})

		corpo := map[string]any{
			"request_id":    requestID,
			"veredito":      resp.Veredito,
			"motivo":        resp.Motivo,
			"categories":    resp.Categories,
			"risk_score":    resp.RiskScore,
			"model_version": resp.ModelVersion,
		}
		// explicação do bloqueio quando nenhuma categoria cruzou o limiar (RF07)
		if resp.CategoriaProvavel != nil {
			corpo["categoria_provavel"] = resp.CategoriaProvavel
		}
		s.writeJSON(w, http.StatusForbidden, corpo)
		return
	}

	// o contexto também volta higienizado pelo Motor de Análise; o target é
	// substituído em seguida, mantendo o campo prompt_higienizado do contrato
	for i, contextMessage := range contextMessages {
		messages[contextMessage.index]["content"] = resp.ContextTextsHigienizadas[i]
	}

	// o prompt enviado ao LLM é o texto higienizado devolvido pelo motor de análise
	finalPrompt := prompt
	if resp.PromptHigienizado != "" {
		finalPrompt = resp.PromptHigienizado
		messages[targetIdx]["content"] = finalPrompt
	}
	payload["messages"] = messages

	s.forwardApproved(w, r, approvedRequest{
		payload:      payload,
		targetIdx:    targetIdx,
		requestID:    requestID,
		findings:     findings,
		start:        start,
		source:       audit.SourceClassifier,
		veredito:     resp.Veredito,
		finalPrompt:  finalPrompt,
		categories:   resp.CategoryIDs(),
		riskScore:    resp.RiskScore,
		nerFindings:  toNerFindings(resp.NerFindings),
		modelVersion: resp.ModelVersion,
	})
}

// approvedRequest reúne os dados do encaminhamento de uma requisição aprovada
type approvedRequest struct {
	payload      map[string]any
	targetIdx    int
	requestID    string
	findings     map[string]int
	start        time.Time
	source       string
	reason       string
	veredito     string
	finalPrompt  string
	categories   []string
	riskScore    float64
	nerFindings  map[string]int
	modelVersion string
}

// forwardApproved grava o prompt higienizado no vault e encaminha a requisição ao LLM
// a resposta do LLM é repassada ao cliente sem alteração
func (s *Server) forwardApproved(w http.ResponseWriter, r *http.Request, a approvedRequest) {
	// apenas o texto higienizado é guardado
	s.vault.Put(vault.Entry{
		RequestID:         a.requestID,
		PromptHigienizado: a.finalPrompt,
		Veredito:          a.veredito,
		Categories:        a.categories,
		RiskScore:         a.riskScore,
		ModelVersion:      a.modelVersion,
	})

	out, err := json.Marshal(a.payload)
	if err != nil {
		s.writeError(w, http.StatusInternalServerError, a.requestID, "falha ao preparar a requisição para o LLM")
		return
	}

	ctx, cancel := context.WithTimeout(r.Context(), s.cfg.LLMTimeout)
	defer cancel()

	llmResp, err := s.llm.Forward(ctx, out)
	if err != nil {
		s.audit.Log(audit.Event{
			RequestID:   a.requestID,
			Decision:    audit.DecisionAllowed,
			Source:      audit.SourceLLMError,
			Reason:      "falha ao encaminhar ao LLM: " + err.Error(),
			Veredito:    a.veredito,
			Findings:    a.findings,
			NerFindings: a.nerFindings,
			LatencyMs:   time.Since(a.start).Milliseconds(),
		})
		s.writeError(w, http.StatusBadGateway, a.requestID, "falha ao contatar a API do LLM")
		return
	}
	defer llmResp.Body.Close()

	if ct := llmResp.Header.Get("Content-Type"); ct != "" {
		w.Header().Set("Content-Type", ct)
	}
	w.WriteHeader(llmResp.StatusCode)
	_, _ = io.Copy(w, llmResp.Body)

	s.audit.Log(audit.Event{
		RequestID:    a.requestID,
		Decision:     audit.DecisionAllowed,
		Source:       a.source,
		Reason:       a.reason,
		Veredito:     a.veredito,
		Categories:   a.categories,
		RiskScore:    a.riskScore,
		Findings:     a.findings,
		NerFindings:  a.nerFindings,
		ModelVersion: a.modelVersion,
		LatencyMs:    time.Since(a.start).Milliseconds(),
	})
}

// handleGetSanitized devolve o prompt higienizado previamente processado
func (s *Server) handleGetSanitized(w http.ResponseWriter, r *http.Request) {
	start := time.Now()
	requestID := r.PathValue("request_id")
	if requestID == "" {
		s.writeError(w, http.StatusBadRequest, "", "request_id é obrigatório")
		return
	}

	if !s.autorizado(r) {
		s.audit.Log(audit.Event{
			RequestID: requestID,
			Decision:  audit.DecisionBlocked,
			Source:    audit.SourceVault,
			Reason:    "consulta não autorizada",
			LatencyMs: time.Since(start).Milliseconds(),
		})
		s.writeError(w, http.StatusUnauthorized, requestID, "consulta não autorizada: informe "+HeaderVaultAPIKey)
		return
	}

	entry, ok := s.vault.Get(requestID)

	reason := "prompt higienizado recuperado"
	if !ok {
		reason = "registro não encontrado ou expirado"
	}
	// a consulta é auditada mesmo quando não encontra o registro
	s.audit.Log(audit.Event{
		RequestID: requestID,
		Decision:  audit.DecisionRead,
		Source:    audit.SourceVault,
		Reason:    reason,
		LatencyMs: time.Since(start).Milliseconds(),
	})

	if !ok {
		s.writeError(w, http.StatusNotFound, requestID, "prompt higienizado não encontrado ou expirado")
		return
	}

	s.writeJSON(w, http.StatusOK, map[string]any{
		"request_id":         entry.RequestID,
		"prompt_higienizado": entry.PromptHigienizado,
		"veredito":           entry.Veredito,
		"categories":         entry.Categories,
		"risk_score":         entry.RiskScore,
		"model_version":      entry.ModelVersion,
		"created_at":         entry.CreatedAt.Format(time.RFC3339),
	})
}

// autorizado confere a chave da rota do RF09; sem VAULT_API_KEY a rota fica aberta
func (s *Server) autorizado(r *http.Request) bool {
	if s.cfg.VaultAPIKey == "" {
		return true
	}
	recebida := r.Header.Get(HeaderVaultAPIKey)
	return subtle.ConstantTimeCompare([]byte(recebida), []byte(s.cfg.VaultAPIKey)) == 1
}

// targetMessageIndex escolhe a mensagem submetida à classificação: a última mensagem do usuário, por ser o prompt efetivamente novo
// sem mensagem de usuário, usa a última mensagem textual.
// o restante do histórico não é descartado: ele segue como contexto higienizado (ver collectContextMessages e a decisão D10)
func targetMessageIndex(messages []map[string]any) int {
	idx := -1
	for i := range messages {
		if _, ok := messages[i]["content"].(string); !ok {
			continue
		}
		if role, _ := messages[i]["role"].(string); role == "user" {
			idx = i
		}
	}
	if idx >= 0 {
		return idx
	}
	for i := len(messages) - 1; i >= 0; i-- {
		if _, ok := messages[i]["content"].(string); ok {
			return i
		}
	}
	return -1
}

// contextMessage liga um texto de contexto à posição original em messages
type contextMessage struct {
	index int
	text  string
}

// collectContextMessages escolhe as mensagens que também passam pelo NER:
// todas as textuais, exceto o target e, por padrão, a mensagem de sistema
func collectContextMessages(messages []map[string]any, targetIdx int, redactSystem bool) []contextMessage {
	context := make([]contextMessage, 0, len(messages))

	for i, message := range messages {
		if i == targetIdx {
			continue
		}
		role, _ := message["role"].(string)
		if role == "system" && !redactSystem {
			continue
		}
		content, ok := message["content"].(string)
		if !ok || strings.TrimSpace(content) == "" {
			continue
		}
		context = append(context, contextMessage{index: i, text: content})
	}

	return context
}

// adquirirVaga reserva uma vaga para a consulta ao Motor de Análise.
//
// a fila é limitada de propósito: sem teto, a latência cresce linearmente com a
// concorrência e o processo acumula requisições em memória. a política é a mesma da
// falha fechada (D6): o que não pode ser analisado é recusado com 429 e Retry-After,
// nunca liberado sem análise
func (s *Server) adquirirVaga(ctx context.Context) (func(), bool) {
	if s.vagas == nil {
		return func() {}, true
	}

	liberar := func() { <-s.vagas }

	select {
	case s.vagas <- struct{}{}:
		return liberar, true
	default:
	}

	if s.cfg.AdmissionTimeout <= 0 {
		return func() {}, false
	}

	espera, cancelar := context.WithTimeout(ctx, s.cfg.AdmissionTimeout)
	defer cancelar()

	select {
	case s.vagas <- struct{}{}:
		return liberar, true
	case <-espera.Done():
		return func() {}, false
	}
}

// analyze consulta o Motor de Análise com o prompt já mascarado por regex
func (s *Server) analyze(ctx context.Context, requestID, prompt string, findings map[string]int, contextTexts []string) (analyzer.Response, error) {
	ctx, cancel := context.WithTimeout(ctx, s.cfg.AnalyzerTimeout)
	defer cancel()

	return s.analyzer.Analyze(ctx, analyzer.Request{
		RequestID:     requestID,
		Text:          prompt,
		ContextTexts:  contextTexts,
		Locale:        LocaleDefault,
		RegexFindings: toRegexFindings(findings),
	})
}

// extractMessages valida e converte o campo `messages` do payload
func extractMessages(payload map[string]any) ([]map[string]any, error) {
	raw, ok := payload["messages"]
	if !ok {
		return nil, errors.New("campo 'messages' ausente na requisição")
	}

	arr, ok := raw.([]any)
	if !ok || len(arr) == 0 {
		return nil, errors.New("campo 'messages' deve ser uma lista não vazia")
	}

	out := make([]map[string]any, 0, len(arr))
	for _, item := range arr {
		m, ok := item.(map[string]any)
		if !ok {
			return nil, errors.New("cada item de 'messages' deve ser um objeto")
		}
		out = append(out, m)
	}
	return out, nil
}

// toNerFindings converte os achados do NER para o mapa de contagens da auditoria,
// descartando entradas vazias ou sem contagem
func toNerFindings(findings []analyzer.NerFinding) map[string]int {
	if len(findings) == 0 {
		return nil
	}

	out := make(map[string]int, len(findings))
	for _, finding := range findings {
		if finding.EntityType == "" || finding.Count <= 0 {
			continue
		}
		out[finding.EntityType] += finding.Count
	}
	if len(out) == 0 {
		return nil
	}
	return out
}

// toRegexFindings converte o mapa de contagens para a lista do contrato, na ordem canônica dos tipos de entidade
func toRegexFindings(findings map[string]int) []analyzer.RegexFinding {
	out := make([]analyzer.RegexFinding, 0, len(findings))
	for _, name := range sanitize.FindingsOrder() {
		if n := findings[string(name)]; n > 0 {
			out = append(out, analyzer.RegexFinding{EntityType: string(name), Count: n})
		}
	}
	return out
}

func (s *Server) writeJSON(w http.ResponseWriter, status int, payload any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.WriteHeader(status)
	if err := json.NewEncoder(w).Encode(payload); err != nil {
		s.log.Error("falha ao escrever resposta JSON", slog.String("erro", err.Error()))
	}
}

func (s *Server) writeError(w http.ResponseWriter, status int, requestID, message string) {
	body := map[string]any{"error": message}
	if requestID != "" {
		body["request_id"] = requestID
	}
	s.writeJSON(w, status, body)
}

// withRecover evita que um pânico derrube o processo e garante resposta ao cliente
func (s *Server) withRecover(next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		defer func() {
			if rec := recover(); rec != nil {
				s.log.Error("pânico recuperado no manipulador HTTP",
					slog.String("rota", r.URL.Path),
					slog.Any("panico", rec),
				)
				s.writeError(w, http.StatusInternalServerError, "", "erro interno do gateway")
			}
		}()
		next.ServeHTTP(w, r)
	})
}

// newRequestID gera um UUID versão 4 sem dependências externas. A falha do gerador aleatório cai em um identificador baseado no relógio
func newRequestID() string {
	var b [16]byte
	if _, err := rand.Read(b[:]); err != nil {
		return fmt.Sprintf("fallback-%d", time.Now().UnixNano())
	}
	b[6] = (b[6] & 0x0f) | 0x40 // versão 4
	b[8] = (b[8] & 0x3f) | 0x80 // variante RFC 4122
	return fmt.Sprintf("%x-%x-%x-%x-%x", b[0:4], b[4:6], b[6:8], b[8:10], b[10:16])
}
