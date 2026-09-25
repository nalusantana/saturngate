package vault

import (
	"strconv"
	"sync"
	"testing"
	"time"
)

func entrada(id string) Entry {
	return Entry{RequestID: id, PromptHigienizado: "texto de " + id}
}

func entradaEm(id string, quando time.Time) Entry {
	e := entrada(id)
	e.CreatedAt = quando
	return e
}

// novoVault sobe o cofre e garante o encerramento da rotina de expiração
func novoVault(t *testing.T, ttl time.Duration, maxEntries int) *Vault {
	t.Helper()

	v := New(ttl, maxEntries)
	t.Cleanup(v.Close)
	return v
}

func TestPutGuardaERecupera(t *testing.T) {
	v := novoVault(t, time.Hour, 10)

	v.Put(entrada("id-1"))

	got, ok := v.Get("id-1")
	if !ok {
		t.Fatal("entrada gravada não foi encontrada")
	}
	if got.PromptHigienizado != "texto de id-1" {
		t.Errorf("prompt = %q, esperado %q", got.PromptHigienizado, "texto de id-1")
	}
	if got.CreatedAt.IsZero() {
		t.Error("Put deveria preencher CreatedAt quando ele não é informado")
	}
	if v.Len() != 1 {
		t.Errorf("Len = %d, esperado 1", v.Len())
	}
}

func TestEntradaSemRequestIdEhIgnorada(t *testing.T) {
	v := novoVault(t, time.Hour, 10)

	v.Put(Entry{PromptHigienizado: "sem identificador"})

	if v.Len() != 0 {
		t.Errorf("Len = %d, esperado 0", v.Len())
	}
}

func TestGetDesconhecidoOuVazioNaoEncontra(t *testing.T) {
	v := novoVault(t, time.Hour, 10)

	if _, ok := v.Get("nao-existe"); ok {
		t.Error("request_id desconhecido não deveria ser encontrado")
	}
	if _, ok := v.Get(""); ok {
		t.Error("request_id vazio não deveria ser encontrado")
	}
}

// o TTL é o que garante que o prompt higienizado não fica guardado indefinidamente
func TestEntradaExpiradaNaoEhDevolvida(t *testing.T) {
	v := novoVault(t, 50*time.Millisecond, 10)

	v.Put(entradaEm("id-1", time.Now().Add(-time.Minute)))

	if _, ok := v.Get("id-1"); ok {
		t.Error("entrada vencida foi devolvida")
	}
	if v.Len() != 0 {
		t.Errorf("Len = %d, esperado 0 depois da leitura que descarta a entrada vencida", v.Len())
	}
}

func TestPutSubstituiAEntradaDoMesmoRequestId(t *testing.T) {
	v := novoVault(t, time.Hour, 10)

	v.Put(entrada("id-1"))
	segunda := entrada("id-1")
	segunda.Veredito = "INSEGURO"
	v.Put(segunda)

	if v.Len() != 1 {
		t.Fatalf("Len = %d, esperado 1", v.Len())
	}

	got, _ := v.Get("id-1")
	if got.Veredito != "INSEGURO" {
		t.Errorf("veredito = %q, esperado INSEGURO", got.Veredito)
	}
}

// o limite de entradas impede que o consumo de memória cresça sem teto
func TestLimiteDeEntradasDescartaAMaisAntiga(t *testing.T) {
	v := novoVault(t, time.Hour, 2)
	agora := time.Now()

	v.Put(entradaEm("id-1", agora.Add(-3*time.Second)))
	v.Put(entradaEm("id-2", agora.Add(-2*time.Second)))
	v.Put(entradaEm("id-3", agora.Add(-time.Second)))

	if v.Len() != 2 {
		t.Fatalf("Len = %d, esperado 2", v.Len())
	}
	if _, ok := v.Get("id-1"); ok {
		t.Error("a entrada mais antiga deveria ter sido descartada")
	}
	if _, ok := v.Get("id-2"); !ok {
		t.Error("id-2 deveria continuar guardado")
	}
	if _, ok := v.Get("id-3"); !ok {
		t.Error("id-3 deveria continuar guardado")
	}
}

func TestLimiteNaoDescartaAoSubstituirAMesmaChave(t *testing.T) {
	v := novoVault(t, time.Hour, 2)
	agora := time.Now()

	v.Put(entradaEm("id-1", agora.Add(-2*time.Second)))
	v.Put(entradaEm("id-2", agora.Add(-time.Second)))
	v.Put(entradaEm("id-1", agora))

	if v.Len() != 2 {
		t.Fatalf("Len = %d, esperado 2", v.Len())
	}
	if _, ok := v.Get("id-2"); !ok {
		t.Error("regravar a mesma chave não deveria descartar outra entrada")
	}
}

func TestLimiteNaoPositivoCaiNoPadrao(t *testing.T) {
	v := novoVault(t, time.Hour, 0)

	if v.maxEntries != defaultMaxEntries {
		t.Errorf("maxEntries = %d, esperado o padrão %d", v.maxEntries, defaultMaxEntries)
	}

	v.Put(entrada("id-1"))
	if _, ok := v.Get("id-1"); !ok {
		t.Error("o cofre deveria funcionar normalmente com o limite padrão")
	}
}

func TestCloseEhIdempotente(t *testing.T) {
	v := New(time.Hour, 10)

	v.Close()
	v.Close()
}

// o cofre é compartilhado entre requisições concorrentes: o limite precisa valer
// sob escrita simultânea. O detector de corrida exige cgo com gcc de 64 bits,
// ausente nesta cadeia de ferramentas, então o teste cobre o que é observável:
// ausência de pânico e respeito ao teto
func TestAcessoConcorrenteRespeitaOLimite(t *testing.T) {
	const limite = 100
	v := novoVault(t, time.Hour, limite)

	var wg sync.WaitGroup
	for i := 0; i < 50; i++ {
		wg.Add(1)
		go func(base int) {
			defer wg.Done()
			for j := 0; j < 10; j++ {
				// 500 identificadores distintos disputam um teto de 100 entradas:
				// o descarte da mais antiga é esperado, o limite não pode ser
				v.Put(entrada("id-" + strconv.Itoa(base*10+j)))
			}
		}(i)
	}
	wg.Wait()

	if v.Len() > limite {
		t.Errorf("Len = %d, esperado no máximo %d", v.Len(), limite)
	}
}

// sem pressão de limite, nenhuma gravação concorrente pode se perder
func TestAcessoConcorrenteNaoPerdeGravacoes(t *testing.T) {
	const total = 200
	v := novoVault(t, time.Hour, total)

	var wg sync.WaitGroup
	for i := 0; i < 20; i++ {
		wg.Add(1)
		go func(base int) {
			defer wg.Done()
			for j := 0; j < 10; j++ {
				v.Put(entrada("id-" + strconv.Itoa(base*10+j)))
			}
		}(i)
	}
	wg.Wait()

	if v.Len() != total {
		t.Errorf("Len = %d, esperado %d", v.Len(), total)
	}
}
