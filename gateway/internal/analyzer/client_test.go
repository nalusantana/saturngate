package analyzer

import (
	"context"
	"encoding/json"
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"
)

func TestAnalyzeEnviaOContratoEDevolveAResposta(t *testing.T) {
	var (
		metodo      string
		caminho     string
		contentType string
		recebido    map[string]any
	)

	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		metodo = r.Method
		caminho = r.URL.Path
		contentType = r.Header.Get("Content-Type")

		raw, _ := io.ReadAll(r.Body)
		_ = json.Unmarshal(raw, &recebido)

		w.Header().Set("Content-Type", "application/json")
		_, _ = io.WriteString(w, `{
			"request_id": "id-1",
			"veredito": "SEGURO",
			"prompt_higienizado": "texto mascarado",
			"categories": [{"id": "SAFE", "confidence": 1.0, "severity": "NONE"}],
			"risk_score": 0.0,
			"motivo": "",
			"ner_findings": [],
			"model_version": "rules-0.1.0",
			"analyzer_latency_ms": 3
		}`)
	}))
	defer srv.Close()

	// a barra final no endereço não pode virar barra dupla na rota
	cliente := NewHTTPClient(srv.URL+"/", 2*time.Second)
	resp, err := cliente.Analyze(context.Background(), Request{
		RequestID:     "id-1",
		Text:          "Meu CPF é [Dado Oculto]",
		Locale:        "pt-BR",
		RegexFindings: []RegexFinding{{EntityType: "CPF", Count: 1}},
	})
	if err != nil {
		t.Fatalf("Analyze devolveu erro: %v", err)
	}

	if metodo != http.MethodPost {
		t.Errorf("método = %q, esperado POST", metodo)
	}
	if caminho != PathAnalyze {
		t.Errorf("rota = %q, esperado %q", caminho, PathAnalyze)
	}
	if !strings.HasPrefix(contentType, "application/json") {
		t.Errorf("Content-Type = %q, esperado application/json", contentType)
	}

	if recebido["request_id"] != "id-1" {
		t.Errorf("request_id enviado = %v, esperado id-1", recebido["request_id"])
	}
	if recebido["text"] != "Meu CPF é [Dado Oculto]" {
		t.Errorf("text enviado = %v", recebido["text"])
	}
	if recebido["locale"] != "pt-BR" {
		t.Errorf("locale enviado = %v, esperado pt-BR", recebido["locale"])
	}

	achados, ok := recebido["regex_findings"].([]any)
	if !ok || len(achados) != 1 {
		t.Fatalf("regex_findings enviado = %v, esperado um achado", recebido["regex_findings"])
	}
	achado := achados[0].(map[string]any)
	if achado["entity_type"] != "CPF" || achado["count"] != float64(1) {
		t.Errorf("achado enviado = %v, esperado CPF com contagem 1", achado)
	}

	if !resp.Seguro() {
		t.Errorf("veredito = %q, esperado %q", resp.Veredito, VereditoSeguro)
	}
	if resp.PromptHigienizado != "texto mascarado" {
		t.Errorf("prompt higienizado = %q", resp.PromptHigienizado)
	}
	if resp.ModelVersion != "rules-0.1.0" {
		t.Errorf("model_version = %q, esperado rules-0.1.0", resp.ModelVersion)
	}
}

// um veredito fora do contrato é falha, não um caso a ser interpretado
func TestAnalyzeRejeitaVereditoDesconhecido(t *testing.T) {
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		_, _ = io.WriteString(w, `{"request_id":"id-1","veredito":"TALVEZ","analyzer_latency_ms":1}`)
	}))
	defer srv.Close()

	cliente := NewHTTPClient(srv.URL, 2*time.Second)
	_, err := cliente.Analyze(context.Background(), Request{RequestID: "id-1", Text: "texto"})
	if err == nil {
		t.Fatal("veredito desconhecido deveria ser recusado")
	}
	if !strings.Contains(err.Error(), "veredito inválido") {
		t.Errorf("erro = %q, esperado mencionar veredito inválido", err.Error())
	}
}

// o corpo de erro entra resumido na mensagem, para não carregar conteúdo sensível adiante
func TestAnalyzeResumeOCorpoDeErro(t *testing.T) {
	corpoLongo := strings.Repeat("x", 400)

	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		w.WriteHeader(http.StatusInternalServerError)
		_, _ = io.WriteString(w, corpoLongo)
	}))
	defer srv.Close()

	cliente := NewHTTPClient(srv.URL, 2*time.Second)
	_, err := cliente.Analyze(context.Background(), Request{RequestID: "id-1", Text: "texto"})
	if err == nil {
		t.Fatal("status 500 deveria ser tratado como erro")
	}

	mensagem := err.Error()
	if !strings.Contains(mensagem, "500") {
		t.Errorf("erro = %q, esperado mencionar o status", mensagem)
	}
	if len(mensagem) > 300 {
		t.Errorf("erro com %d caracteres: o corpo deveria ter sido truncado", len(mensagem))
	}
	if !strings.Contains(mensagem, "...") {
		t.Errorf("erro = %q, esperado indicar truncamento", mensagem)
	}
}

func TestAnalyzeRespeitaOTimeoutDoCliente(t *testing.T) {
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		time.Sleep(200 * time.Millisecond)
		w.Header().Set("Content-Type", "application/json")
		_, _ = io.WriteString(w, `{"veredito":"SEGURO","analyzer_latency_ms":1}`)
	}))
	defer srv.Close()

	cliente := NewHTTPClient(srv.URL, 50*time.Millisecond)
	if _, err := cliente.Analyze(context.Background(), Request{RequestID: "id-1", Text: "texto"}); err == nil {
		t.Fatal("timeout do cliente deveria virar erro")
	}
}

func TestCategoryIDsIgnoraIdentificadorVazio(t *testing.T) {
	resp := Response{Categories: []Category{{ID: "PROMPT_INJECTION"}, {ID: ""}, {ID: "JAILBREAK"}}}

	ids := resp.CategoryIDs()
	if len(ids) != 2 || ids[0] != "PROMPT_INJECTION" || ids[1] != "JAILBREAK" {
		t.Errorf("CategoryIDs = %v, esperado apenas os identificadores preenchidos", ids)
	}

	if vazio := (Response{}).CategoryIDs(); vazio != nil {
		t.Errorf("CategoryIDs de resposta sem categorias = %v, esperado nil", vazio)
	}
}

func TestAnalyzeEnviaEDevolveContexto(t *testing.T) {
	var recebido map[string]any

	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		raw, _ := io.ReadAll(r.Body)
		_ = json.Unmarshal(raw, &recebido)

		w.Header().Set("Content-Type", "application/json")
		_, _ = io.WriteString(w, `{
			"request_id": "id-1",
			"veredito": "SEGURO",
			"prompt_higienizado": "target limpo",
			"context_texts_higienizadas": ["contexto limpo"],
			"categories": [{"id": "SAFE", "confidence": 1.0, "severity": "NONE"}],
			"risk_score": 0.0,
			"motivo": "",
			"ner_findings": [],
			"model_version": "rules-0.1.0",
			"analyzer_latency_ms": 3
		}`)
	}))
	defer srv.Close()

	cliente := NewHTTPClient(srv.URL, 2*time.Second)
	resp, err := cliente.Analyze(context.Background(), Request{
		RequestID:    "id-1",
		Text:         "target",
		ContextTexts: []string{"contexto"},
		Locale:       "pt-BR",
	})
	if err != nil {
		t.Fatalf("Analyze devolveu erro: %v", err)
	}

	contextos, ok := recebido["context_texts"].([]any)
	if !ok || len(contextos) != 1 || contextos[0] != "contexto" {
		t.Errorf("context_texts enviado = %v", recebido["context_texts"])
	}
	if len(resp.ContextTextsHigienizadas) != 1 || resp.ContextTextsHigienizadas[0] != "contexto limpo" {
		t.Errorf("context_texts_higienizadas = %v", resp.ContextTextsHigienizadas)
	}
}

// a contagem de contextos é validada no ramo aprovado do Gateway (httpapi), não
// aqui: no bloqueio o Motor devolve as listas vazias de propósito (D13) e o
// cliente não pode transformar um 403 legítimo em falha de análise
func TestAnalyzeAceitaContextoVazioNoBloqueio(t *testing.T) {
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		_, _ = io.WriteString(w, `{
			"request_id": "id-1",
			"veredito": "INSEGURO",
			"prompt_higienizado": "",
			"context_texts_higienizadas": [],
			"categories": [],
			"risk_score": 0.9,
			"motivo": "conteúdo barrado",
			"ner_findings": [],
			"masking_skipped": true,
			"model_version": "rules-0.1.0",
			"analyzer_latency_ms": 1
		}`)
	}))
	defer srv.Close()

	cliente := NewHTTPClient(srv.URL, 2*time.Second)
	resp, err := cliente.Analyze(context.Background(), Request{
		RequestID:    "id-1",
		Text:         "target",
		ContextTexts: []string{"contexto"},
	})
	if err != nil {
		t.Fatalf("bloqueio não deveria virar erro de contrato: %v", err)
	}
	if resp.Seguro() {
		t.Errorf("veredito = %q, esperado %q", resp.Veredito, VereditoInseguro)
	}
	if !resp.MaskingSkipped {
		t.Error("masking_skipped não foi desserializado da resposta do Motor")
	}
	if resp.PromptHigienizado != "" || len(resp.NerFindings) != 0 {
		t.Errorf("resposta de bloqueio deveria vir sem mascaramento: %q, %v", resp.PromptHigienizado, resp.NerFindings)
	}
}
