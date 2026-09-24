// vault armazena o prompt higienizado para consulta posterior
package vault

import (
	"sync"
	"time"
)

// entry é o registro mantido para uma requisição processada
type Entry struct {
	RequestID         string
	PromptHigienizado string
	Veredito          string
	Categories        []string
	RiskScore         float64
	ModelVersion      string
	CreatedAt         time.Time
}

// vault é um armazenamento em memória com expiração por TTL
type Vault struct {
	mu    sync.RWMutex
	items map[string]Entry
	ttl   time.Duration
	stop  chan struct{}
	once  sync.Once
}

// new cria um vault com o ttl informado e inicia a rotina de expiração
func New(ttl time.Duration) *Vault {
	v := &Vault{
		items: make(map[string]Entry),
		ttl:   ttl,
		stop:  make(chan struct{}),
	}
	go v.janitor()
	return v
}

// Put guarda uma entrada, entradas sem request_id são ignoradas
func (v *Vault) Put(e Entry) {
	if e.RequestID == "" {
		return
	}
	if e.CreatedAt.IsZero() {
		e.CreatedAt = time.Now().UTC()
	}
	v.mu.Lock()
	v.items[e.RequestID] = e
	v.mu.Unlock()
}

// Get devolve a entrada, ou false se ela não existe ou já expirou
func (v *Vault) Get(requestID string) (Entry, bool) {
	if requestID == "" {
		return Entry{}, false
	}

	v.mu.RLock()
	e, ok := v.items[requestID]
	v.mu.RUnlock()
	if !ok {
		return Entry{}, false
	}

	if time.Since(e.CreatedAt) > v.ttl {
		v.mu.Lock()
		delete(v.items, requestID)
		v.mu.Unlock()
		return Entry{}, false
	}
	return e, true
}

// len devolve a quantidade de entradas vivas
func (v *Vault) Len() int {
	v.mu.RLock()
	defer v.mu.RUnlock()
	return len(v.items)
}

// close encerra a rotina de expiração
func (v *Vault) Close() {
	v.once.Do(func() { close(v.stop) })
}

// janitor varre as entradas expiradas em intervalos de metade do TTL, no mínimo de um segundo
func (v *Vault) janitor() {
	interval := v.ttl / 2
	if interval < time.Second {
		interval = time.Second
	}

	ticker := time.NewTicker(interval)
	defer ticker.Stop()

	for {
		select {
		case <-v.stop:
			return
		case <-ticker.C:
			v.evictExpired()
		}
	}
}

func (v *Vault) evictExpired() {
	now := time.Now()

	v.mu.Lock()
	defer v.mu.Unlock()
	for id, e := range v.items {
		if now.Sub(e.CreatedAt) > v.ttl {
			delete(v.items, id)
		}
	}
}
