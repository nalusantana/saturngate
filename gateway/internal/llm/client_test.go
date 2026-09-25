package llm

import (
	"context"
	"io"
	"net/http"
	"net/http/httptest"
	"testing"
	"time"
)

func TestForwardEnviaCorpoECabecalhos(t *testing.T) {
	var (
		metodo      string
		caminho     string
		contentType string
		accept      string
		corpo       string
	)

	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		metodo = r.Method
		caminho = r.URL.Path
		contentType = r.Header.Get("Content-Type")
		accept = r.Header.Get("Accept")

		raw, _ := io.ReadAll(r.Body)
		corpo = string(raw)

		w.Header().Set("Content-Type", "application/json; charset=utf-8")
		_, _ = io.WriteString(w, `{"id":"chatcmpl-mock"}`)
	}))
	defer srv.Close()

	cliente := New(srv.URL, "/v1/chat/completions", 2*time.Second)
	resp, err := cliente.Forward(context.Background(), []byte(`{"model":"mock-model","messages":[]}`))
	if err != nil {
		t.Fatalf("Forward devolveu erro: %v", err)
	}
	defer resp.Body.Close()

	if metodo != http.MethodPost {
		t.Errorf("método = %q, esperado POST", metodo)
	}
	if caminho != "/v1/chat/completions" {
		t.Errorf("rota = %q, esperado /v1/chat/completions", caminho)
	}
	if contentType != "application/json" {
		t.Errorf("Content-Type = %q, esperado application/json", contentType)
	}
	if accept != "application/json" {
		t.Errorf("Accept = %q, esperado application/json", accept)
	}
	if corpo != `{"model":"mock-model","messages":[]}` {
		t.Errorf("corpo recebido pelo LLM = %q", corpo)
	}

	if resp.StatusCode != http.StatusOK {
		t.Errorf("status = %d, esperado 200", resp.StatusCode)
	}

	lido, _ := io.ReadAll(resp.Body)
	if string(lido) != `{"id":"chatcmpl-mock"}` {
		t.Errorf("corpo da resposta = %q", string(lido))
	}
}

func TestForwardDevolveOStatusDoUpstream(t *testing.T) {
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		w.WriteHeader(http.StatusTooManyRequests)
		_, _ = io.WriteString(w, `{"error":"limite de uso"}`)
	}))
	defer srv.Close()

	cliente := New(srv.URL, "/v1/chat/completions", 2*time.Second)
	resp, err := cliente.Forward(context.Background(), []byte(`{}`))
	if err != nil {
		t.Fatalf("Forward devolveu erro: %v", err)
	}
	defer resp.Body.Close()

	// quem decide o que fazer com o status é a camada HTTP: o cliente não reescreve
	if resp.StatusCode != http.StatusTooManyRequests {
		t.Errorf("status = %d, esperado 429", resp.StatusCode)
	}
}

func TestTargetMontaAUrlDeDestino(t *testing.T) {
	casos := []struct {
		nome     string
		baseURL  string
		path     string
		esperado string
	}{
		{"barra final no endereço", "http://llm:9000/", "/v1/chat/completions", "http://llm:9000/v1/chat/completions"},
		{"endereço sem barra", "http://llm:9000", "/v1/chat/completions", "http://llm:9000/v1/chat/completions"},
		{"rota padrão quando o path é vazio", "http://llm:9000", "", "http://llm:9000/v1/chat/completions"},
		{"rota alternativa", "http://llm:9000", "/v2/gerar", "http://llm:9000/v2/gerar"},
	}

	for _, caso := range casos {
		t.Run(caso.nome, func(t *testing.T) {
			cliente := New(caso.baseURL, caso.path, time.Second)
			if got := cliente.Target(); got != caso.esperado {
				t.Errorf("Target() = %q, esperado %q", got, caso.esperado)
			}
		})
	}
}
