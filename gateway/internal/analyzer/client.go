// package analyzer é o cliente HTTP do motor de análise
//
// a interface Analyzer isola a camada HTTP do gateway do protocolo usado na integração: a comunicação parte de REST/JSON e pode migrar para gRPC sem
// alterar os manipuladores
package analyzer

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"strings"
	"time"
)

// valores válidos do campo `veredito`
const (
	VereditoSeguro   = "SEGURO"
	VereditoInseguro = "INSEGURO"
)

// pathanalyze é a rota do Motor de Análise
const PathAnalyze = "/v1/analyze"

// regexfinding informa, por tipo, quantos padrões fixos o gateway mascarou
// não carrega valores
type RegexFinding struct {
	EntityType string `json:"entity_type"`
	Count      int    `json:"count"`
}

// request é o payload enviado ao Motor de Análise
type Request struct {
	RequestID     string         `json:"request_id"`
	Text          string         `json:"text"`
	ContextTexts  []string       `json:"context_texts,omitempty"`
	RegexFindings []RegexFinding `json:"regex_findings"`
	Locale        string         `json:"locale"`
}

// category é uma violação identificada pelo classificador
type Category struct {
	ID         string  `json:"id"`
	Confidence float64 `json:"confidence"`
	Severity   string  `json:"severity"`
}

// nerfinding informa, por tipo, quantas entidades contextuais foram mascaradas
type NerFinding struct {
	EntityType string `json:"entity_type"`
	Count      int    `json:"count"`
}

// response é a resposta do Motor de Análise: veredito, prompt higienizado e metadados de auditoria
type Response struct {
	RequestID                string       `json:"request_id"`
	Veredito                 string       `json:"veredito"`
	PromptHigienizado        string       `json:"prompt_higienizado"`
	ContextTextsHigienizadas []string     `json:"context_texts_higienizadas"`
	Categories               []Category   `json:"categories"`
	CategoriaProvavel        *Category    `json:"categoria_provavel,omitempty"`
	RiskScore                float64      `json:"risk_score"`
	Motivo                   string       `json:"motivo"`
	NerFindings              []NerFinding `json:"ner_findings"`
	// MaskingSkipped indica que o mascaramento contextual foi pulado no bloqueio (D13),
	// e não que a análise não encontrou PII: a distinção vai para a auditoria
	MaskingSkipped    bool   `json:"masking_skipped"`
	ModelVersion      string `json:"model_version"`
	AnalyzerLatencyMs int64  `json:"analyzer_latency_ms"`
}

// seguro informa se o veredito libera a requisição
func (r Response) Seguro() bool { return r.Veredito == VereditoSeguro }

// categoryids devolve apenas os identificadores das categorias, para auditoria
func (r Response) CategoryIDs() []string {
	if len(r.Categories) == 0 {
		return nil
	}
	ids := make([]string, 0, len(r.Categories))
	for _, c := range r.Categories {
		if c.ID != "" {
			ids = append(ids, c.ID)
		}
	}
	return ids
}

// analyzer é a abstração de comunicação com o Motor de Análise
type Analyzer interface {
	Analyze(ctx context.Context, req Request) (Response, error)
}

// HTTPClient implementa analyzer sobre REST/JSON
type HTTPClient struct {
	baseURL string
	hc      *http.Client
}

// NewHTTPClient cria o cliente REST para o Motor de Análise
func NewHTTPClient(baseURL string, timeout time.Duration) *HTTPClient {
	return &HTTPClient{
		baseURL: strings.TrimRight(baseURL, "/"),
		hc:      &http.Client{Timeout: timeout},
	}
}

// analyze envia o texto já mascarado por regex e devolve o veredito e o prompt higienizado
func (c *HTTPClient) Analyze(ctx context.Context, req Request) (Response, error) {
	var out Response

	body, err := json.Marshal(req)
	if err != nil {
		return out, fmt.Errorf("serializando requisição de análise: %w", err)
	}

	httpReq, err := http.NewRequestWithContext(ctx, http.MethodPost, c.baseURL+PathAnalyze, bytes.NewReader(body))
	if err != nil {
		return out, fmt.Errorf("montando requisição de análise: %w", err)
	}
	httpReq.Header.Set("Content-Type", "application/json")
	httpReq.Header.Set("Accept", "application/json")

	resp, err := c.hc.Do(httpReq)
	if err != nil {
		return out, fmt.Errorf("chamando o Motor de Análise: %w", err)
	}
	defer resp.Body.Close()

	// o corpo é truncado antes de entrar na mensagem de erro, para não propagar conteúdo potencialmente sensível para os logs
	respBody, err := io.ReadAll(io.LimitReader(resp.Body, 1<<20))
	if err != nil {
		return out, fmt.Errorf("lendo resposta do Motor de Análise: %w", err)
	}

	if resp.StatusCode != http.StatusOK {
		snippet := strings.TrimSpace(string(respBody))
		if len(snippet) > 200 {
			snippet = snippet[:200] + "..."
		}
		return out, fmt.Errorf("Motor de Análise respondeu %d: %s", resp.StatusCode, snippet)
	}

	if err := json.Unmarshal(respBody, &out); err != nil {
		return out, fmt.Errorf("desserializando resposta do Motor de Análise: %w", err)
	}

	// veredito desconhecido é tratado como falha: o gateway não decide por conta própria quando o contrato não foi cumprido (postura fail-closed)
	if out.Veredito != VereditoSeguro && out.Veredito != VereditoInseguro {
		return out, fmt.Errorf("veredito inválido recebido do Motor de Análise: %q", out.Veredito)
	}

	// a contagem de contextos higienizados NÃO é validada aqui: no bloqueio o Motor
	// devolve as listas vazias de propósito (D13) e o contrato só importa no ramo
	// aprovado, que é quem consome o mapeamento. A checagem vive em httpapi.handleChatCompletions
	return out, nil
}
