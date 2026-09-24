// package sanitize aplica a camada de DLP por expressão regular do gateway
//
// reconhece os padrões fixos de PII — e-mail, CPF, CNPJ e telefone — e os substitui por tags de ofuscação antes de qualquer chamada ao Motor de Análise
// o mascaramento contextual por NER é responsabilidade daquele serviço
package sanitize

import (
	"fmt"
	"regexp"
	"strings"
)

// EntityType identifica a categoria de dado sensível reconhecida
type EntityType string

const (
	EntityEmail EntityType = "EMAIL"
	EntityCNPJ  EntityType = "CNPJ"
	EntityCPF   EntityType = "CPF"
	EntityPhone EntityType = "PHONE"
)

// entityOrder é a ordem canônica de apresentação dos achados, usada para que a saída seja determinística
var entityOrder = []EntityType{EntityEmail, EntityCNPJ, EntityCPF, EntityPhone}

// findingsorder devolve os tipos de entidade na ordem canônica
func FindingsOrder() []EntityType {
	return append([]EntityType(nil), entityOrder...)
}

// finding registra quantas ocorrências de um tipo foram mascaradas
// o tipo não possui campo de valor, proibido armazenar o dado sensível e este registro alimenta o log de auditoria
type Finding struct {
	EntityType EntityType `json:"entity_type"`
	Count      int        `json:"count"`
}

// result é o resultado do mascaramento de um texto
type Result struct {
	// Text é o texto com as ocorrências substituídas pelas tags de ofuscação
	Text string
	// Findings indica quantas ocorrências de cada tipo foram mascaradas
	Findings []Finding
}

// hasfindings informa se algum dado sensível foi mascarado
func (r Result) HasFindings() bool { return len(r.Findings) > 0 }

type rule struct {
	name     EntityType
	re       *regexp.Regexp
	validate func(string) bool
}

// masker aplica as regras de mascaramento
// é seguro para uso concorrente, as expressões são compiladas uma única vez e não há estado mutável
type Masker struct {
	style string
	rules []rule
}

// new cria um masker
// o estilo aceita "generic" ([Dado Oculto]) ou "typed" ([CPF_1])
func New(style string) *Masker {
	if style != "typed" {
		style = "generic"
	}

	rules := []rule{
		{
			name: EntityEmail,
			re:   regexp.MustCompile(`[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}`),
		},
		{
			// CNPJ antes de CPF: o padrão do CPF poderia casar dentro de um CNPJ
			name:     EntityCNPJ,
			re:       regexp.MustCompile(`\b\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2}\b`),
			validate: validCNPJ,
		},
		{
			name:     EntityCPF,
			re:       regexp.MustCompile(`\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b`),
			validate: validCPF,
		},
		{
			// telefone brasileiro exige estrutura explícita (+55, parênteses de DDD ou hífen) para não casar sequências numéricas arbitrárias
			name: EntityPhone,
			re:   regexp.MustCompile(`\+55[\s.\-]?\(?\d{2}\)?[\s.\-]?9?\d{4}[\s.\-]?\d{4}`),
		},
		{
			name: EntityPhone,
			re:   regexp.MustCompile(`\(\d{2}\)[\s.\-]?9?\d{4}[\s.\-]?\d{4}`),
		},
		{
			name: EntityPhone,
			re:   regexp.MustCompile(`\b\d{2}[\s.\-]?9?\d{4}-\d{4}\b`),
		},
		{
			// celular sem DDD (9 + 4 dígitos + hífen + 4 dígitos)
			name: EntityPhone,
			re:   regexp.MustCompile(`\b9\d{4}-\d{4}\b`),
		},
	}

	return &Masker{style: style, rules: rules}
}

// Mask substitui as ocorrências de PII no texto por tags de ofuscação
func (m *Masker) Mask(text string) Result {
	if strings.TrimSpace(text) == "" {
		return Result{Text: text}
	}

	out := text
	counts := make(map[EntityType]int, len(entityOrder))
	seq := make(map[EntityType]int, len(entityOrder))

	for _, r := range m.rules {
		out = r.re.ReplaceAllStringFunc(out, func(match string) string {
			if r.validate != nil && !r.validate(match) {
				return match
			}
			seq[r.name]++
			counts[r.name]++
			return m.placeholder(r.name, seq[r.name])
		})
	}

	res := Result{Text: out}
	for _, name := range entityOrder {
		if n := counts[name]; n > 0 {
			res.Findings = append(res.Findings, Finding{EntityType: name, Count: n})
		}
	}
	return res
}

func (m *Masker) placeholder(name EntityType, idx int) string {
	if m.style == "typed" {
		return fmt.Sprintf("[%s_%d]", name, idx)
	}
	return "[Dado Oculto]"
}

// digits extrai os dígitos de s, preservando a ordem
func digits(s string) []byte {
	out := make([]byte, 0, len(s))
	for i := 0; i < len(s); i++ {
		if s[i] >= '0' && s[i] <= '9' {
			out = append(out, s[i])
		}
	}
	return out
}

// allSameDigits detecta sequências repetidas (111.111.111-11), que passam na validação aritmética mas não são documentos reais
func allSameDigits(d []byte) bool {
	for i := 1; i < len(d); i++ {
		if d[i] != d[0] {
			return false
		}
	}
	return true
}

// confere os dígitos verificadores, o que elimina a maior parte dos falsos positivos de uma regex apenas sintática
func validCPF(s string) bool {
	d := digits(s)
	if len(d) != 11 || allSameDigits(d) {
		return false
	}

	sum := 0
	for i := 0; i < 9; i++ {
		sum += int(d[i]-'0') * (10 - i)
	}
	check := (sum * 10) % 11
	if check == 10 {
		check = 0
	}
	if check != int(d[9]-'0') {
		return false
	}

	sum = 0
	for i := 0; i < 10; i++ {
		sum += int(d[i]-'0') * (11 - i)
	}
	check = (sum * 10) % 11
	if check == 10 {
		check = 0
	}
	return check == int(d[10]-'0')
}

// validCNPJ confere os dígitos verificadores do CNPJ numérico
func validCNPJ(s string) bool {
	d := digits(s)
	if len(d) != 14 || allSameDigits(d) {
		return false
	}

	w1 := []int{5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2}
	sum := 0
	for i := 0; i < 12; i++ {
		sum += int(d[i]-'0') * w1[i]
	}
	rem := sum % 11
	dv1 := 0
	if rem >= 2 {
		dv1 = 11 - rem
	}
	if dv1 != int(d[12]-'0') {
		return false
	}

	w2 := []int{6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2}
	sum = 0
	for i := 0; i < 13; i++ {
		sum += int(d[i]-'0') * w2[i]
	}
	rem = sum % 11
	dv2 := 0
	if rem >= 2 {
		dv2 = 11 - rem
	}
	return dv2 == int(d[13]-'0')
}
