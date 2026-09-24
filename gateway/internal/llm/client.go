// package llm encaminha as requisições aprovadas para a API do LLM
//
// atua como proxy: recebe o corpo já sanitizado, repassa ao LLM e devolve a resposta ao cliente
// em desenvolvimento o destino é o serviço mock-llm do docker compose em produção, um endpoint compatível com o padrão OpenAI
package llm

import (
	"bytes"
	"context"
	"fmt"
	"net/http"
	"strings"
	"time"
)

// client é um proxy HTTP para o LLM upstream
type Client struct {
	baseURL string
	path    string
	hc      *http.Client
}

// new cria o cliente do LLM
func New(baseURL, path string, timeout time.Duration) *Client {
	if path == "" {
		path = "/v1/chat/completions"
	}
	return &Client{
		baseURL: strings.TrimRight(baseURL, "/"),
		path:    path,
		hc:      &http.Client{Timeout: timeout},
	}
}

// target devolve a URL de destino, usada no log de inicialização
func (c *Client) Target() string { return c.baseURL + c.path }

// envia o corpo já sanitizado e devolve a resposta bruta do LLM
// !! fechar resp.Body é responsabilidade do chamador !!!
func (c *Client) Forward(ctx context.Context, body []byte) (*http.Response, error) {
	req, err := http.NewRequestWithContext(ctx, http.MethodPost, c.baseURL+c.path, bytes.NewReader(body))
	if err != nil {
		return nil, fmt.Errorf("montando requisição ao LLM: %w", err)
	}
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set("Accept", "application/json")

	resp, err := c.hc.Do(req)
	if err != nil {
		return nil, fmt.Errorf("encaminhando ao LLM: %w", err)
	}
	return resp, nil
}
