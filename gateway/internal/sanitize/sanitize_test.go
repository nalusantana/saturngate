package sanitize

import (
	"strings"
	"testing"
)

func TestMaskGeneric(t *testing.T) {
	m := New("generic")

	tests := []struct {
		name      string
		in        string
		want      string
		wantTypes map[EntityType]int
	}{
		{
			name:      "email é mascarado",
			in:        "Envie o contrato para joao.silva@escritorio.com.br hoje.",
			want:      "Envie o contrato para [Dado Oculto] hoje.",
			wantTypes: map[EntityType]int{EntityEmail: 1},
		},
		{
			name:      "CPF válido é mascarado",
			in:        "Meu CPF é 123.456.789-09.",
			want:      "Meu CPF é [Dado Oculto].",
			wantTypes: map[EntityType]int{EntityCPF: 1},
		},
		{
			name:      "CPF válido sem pontuação é mascarado",
			in:        "CPF 52998224725 do cliente.",
			want:      "CPF [Dado Oculto] do cliente.",
			wantTypes: map[EntityType]int{EntityCPF: 1},
		},
		{
			name:      "CPF válido com espaço no lugar do ponto é mascarado",
			in:        "Meu CPF é 123 456 789 09, informado no cadastro.",
			want:      "Meu CPF é [Dado Oculto], informado no cadastro.",
			wantTypes: map[EntityType]int{EntityCPF: 1},
		},
		{
			name:      "sequência espaçada com DV inválido é preservada",
			in:        "Protocolo 123 456 789 00 registrado.",
			want:      "Protocolo 123 456 789 00 registrado.",
			wantTypes: map[EntityType]int{},
		},
		{
			name:      "CPF com dígito verificador inválido é preservado",
			in:        "Protocolo 123.456.789-00 registrado.",
			want:      "Protocolo 123.456.789-00 registrado.",
			wantTypes: map[EntityType]int{},
		},
		{
			name:      "sequência repetida não é CPF",
			in:        "Código 111.111.111-11 interno.",
			want:      "Código 111.111.111-11 interno.",
			wantTypes: map[EntityType]int{},
		},
		{
			name:      "CNPJ válido é mascarado",
			in:        "A empresa 11.222.333/0001-81 é a contratante.",
			want:      "A empresa [Dado Oculto] é a contratante.",
			wantTypes: map[EntityType]int{EntityCNPJ: 1},
		},
		{
			name:      "CNPJ com dígito verificador inválido é preservado",
			in:        "A empresa 11.222.333/0001-99 consta no cadastro.",
			want:      "A empresa 11.222.333/0001-99 consta no cadastro.",
			wantTypes: map[EntityType]int{},
		},
		{
			name:      "telefone com DDD entre parênteses é mascarado",
			in:        "Ligue para (11) 98765-4321 amanhã.",
			want:      "Ligue para [Dado Oculto] amanhã.",
			wantTypes: map[EntityType]int{EntityPhone: 1},
		},
		{
			name:      "telefone com +55 é mascarado",
			in:        "Contato: +55 11 98765-4321.",
			want:      "Contato: [Dado Oculto].",
			wantTypes: map[EntityType]int{EntityPhone: 1},
		},
		{
			name:      "telefone com DDD separado por espaço é mascarado",
			in:        "Telefone 11 98765-4321 para retorno.",
			want:      "Telefone [Dado Oculto] para retorno.",
			wantTypes: map[EntityType]int{EntityPhone: 1},
		},
		{
			name:      "celular sem DDD é mascarado",
			in:        "Chamar no 98765-4321 depois.",
			want:      "Chamar no [Dado Oculto] depois.",
			wantTypes: map[EntityType]int{EntityPhone: 1},
		},
		{
			name:      "texto sem PII permanece intacto",
			in:        "Preciso de ajuda para redigir um contrato de prestação de serviços.",
			want:      "Preciso de ajuda para redigir um contrato de prestação de serviços.",
			wantTypes: map[EntityType]int{},
		},
		{
			name:      "sequência longa de zeros não é CNPJ",
			in:        "Referência 00000000000000 no sistema.",
			want:      "Referência 00000000000000 no sistema.",
			wantTypes: map[EntityType]int{},
		},
		{
			name: "múltiplos tipos na mesma frase",
			in:   "Sou João, CPF 123.456.789-09, e-mail joao@x.com.br, tel (11) 98765-4321.",
			want: "Sou João, CPF [Dado Oculto], e-mail [Dado Oculto], tel [Dado Oculto].",
			wantTypes: map[EntityType]int{
				EntityEmail: 1,
				EntityCPF:   1,
				EntityPhone: 1,
			},
		},
		{
			name:      "duas ocorrências do mesmo tipo são contadas",
			in:        "De joao@x.com.br para maria@y.com.br.",
			want:      "De [Dado Oculto] para [Dado Oculto].",
			wantTypes: map[EntityType]int{EntityEmail: 2},
		},
	}

	for _, tc := range tests {
		t.Run(tc.name, func(t *testing.T) {
			got := m.Mask(tc.in)
			if got.Text != tc.want {
				t.Errorf("texto mascarado divergente\n recebido: %q\n esperado: %q", got.Text, tc.want)
			}

			gotTypes := make(map[EntityType]int, len(got.Findings))
			for _, f := range got.Findings {
				gotTypes[f.EntityType] = f.Count
			}
			if len(gotTypes) != len(tc.wantTypes) {
				t.Fatalf("achados divergentes: recebido %v, esperado %v", gotTypes, tc.wantTypes)
			}
			for k, v := range tc.wantTypes {
				if gotTypes[k] != v {
					t.Errorf("contagem de %s: recebido %d, esperado %d", k, gotTypes[k], v)
				}
			}
		})
	}
}

func TestMaskTyped(t *testing.T) {
	m := New("typed")

	in := "CPF 123.456.789-09, e-mail joao@x.com.br e outro em maria@y.com.br."
	got := m.Mask(in)

	want := "CPF [CPF_1], e-mail [EMAIL_1] e outro em [EMAIL_2]."
	if got.Text != want {
		t.Errorf("placeholders tipados divergentes\n recebido: %q\n esperado: %q", got.Text, want)
	}
}

func TestMaskEmptyAndWhitespace(t *testing.T) {
	m := New("generic")

	for _, in := range []string{"", "   ", "\n\t"} {
		got := m.Mask(in)
		if got.Text != in {
			t.Errorf("texto vazio alterado: recebido %q, esperado %q", got.Text, in)
		}
		if got.HasFindings() {
			t.Errorf("texto vazio não deveria gerar achados: %v", got.Findings)
		}
	}
}

// nenhum valor original pode vazar para os achados
func TestFindingsNaoVazamOValorOriginal(t *testing.T) {
	m := New("generic")

	const segredo = "123.456.789-09"
	got := m.Mask("CPF " + segredo + " do cliente.")

	if got.Text == "CPF "+segredo+" do cliente." {
		t.Fatal("CPF não foi mascarado")
	}
	for _, f := range got.Findings {
		if strings.Contains(string(f.EntityType), segredo) {
			t.Fatalf("valor original vazou no achado: %v", f)
		}
	}
	if got.Text == "" {
		t.Fatal("texto mascarado vazio")
	}
}

func TestValidadoresDeDocumento(t *testing.T) {
	cpfsValidos := []string{"123.456.789-09", "529.982.247-25", "111.444.777-35", "52998224725"}
	for _, c := range cpfsValidos {
		if !validCPF(c) {
			t.Errorf("CPF %q deveria ser válido", c)
		}
	}

	cpfsInvalidos := []string{"123.456.789-00", "111.111.111-11", "000.000.000-00", "123.456.789", ""}
	for _, c := range cpfsInvalidos {
		if validCPF(c) {
			t.Errorf("CPF %q deveria ser inválido", c)
		}
	}

	if !validCNPJ("11.222.333/0001-81") {
		t.Error("CNPJ 11.222.333/0001-81 deveria ser válido")
	}
	for _, c := range []string{"11.222.333/0001-99", "00.000.000/0000-00", "11.222.333/0001", ""} {
		if validCNPJ(c) {
			t.Errorf("CNPJ %q deveria ser inválido", c)
		}
	}
}
