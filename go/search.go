package orgdatacore

import (
	"strings"
	"unicode"

	"golang.org/x/text/cases"
	"golang.org/x/text/unicode/norm"
)

// MatchKind distinguishes suggestions from authoritative lookup results.
type MatchKind string

const (
	MatchExact      MatchKind = "exact"
	MatchWord       MatchKind = "word"
	MatchSuggestion MatchKind = "suggestion"
	minTypoLength             = 5
)

type searchQuery struct {
	text  string
	words map[string]bool
	fuzzy bool
}

var searchFold = cases.Fold()

func searchKey(text string) string {
	// Reorder combining marks before folding can turn them into letters.
	decomposed := norm.NFD.String(strings.TrimSpace(text))
	return norm.NFC.String(searchFold.String(decomposed))
}

func searchWords(text string) map[string]bool {
	words := make(map[string]bool)
	for _, w := range strings.FieldsFunc(text, func(r rune) bool {
		return !unicode.IsLetter(r) && !unicode.IsNumber(r) && !unicode.IsMark(r) && r != '+' && r != '#'
	}) {
		if word := strings.TrimLeftFunc(w, unicode.IsMark); word != "" {
			words[word] = true
		}
	}
	return words
}

// Allow one edit or adjacent transposition, in linear time.
func oneTypo(left, right string) bool {
	a, b := []rune(left), []rune(right)
	if len(a) > len(b) {
		a, b = b, a
	}
	if len(a) < minTypoLength || len(b)-len(a) > 1 {
		return false
	}
	i := 0
	for i < len(a) && a[i] == b[i] {
		i++
	}
	if len(a) != len(b) {
		return string(a[i:]) == string(b[i+1:])
	}
	if i == len(a) {
		return false
	}
	if string(a[i+1:]) == string(b[i+1:]) {
		return true
	}
	return i+1 < len(a) && a[i] == b[i+1] && a[i+1] == b[i] && string(a[i+2:]) == string(b[i+2:])
}

func newSearchQuery(query string, fuzzy bool) searchQuery {
	text := searchKey(query)
	return searchQuery{text, searchWords(text), fuzzy}
}

func (q searchQuery) match(labels ...string) MatchKind {
	if q.text == "" {
		return ""
	}
	var best MatchKind
labels:
	for _, label := range labels {
		text := searchKey(label)
		if text == q.text {
			return MatchExact
		}
		if len(q.words) == 0 || best == MatchWord {
			continue
		}
		words := searchWords(text)
		missing := ""
		for word := range q.words {
			if !words[word] {
				if !q.fuzzy || missing != "" {
					continue labels
				}
				missing = word
			}
		}
		if missing == "" {
			best = MatchWord
			continue
		}
		for word := range words {
			if !q.words[word] && oneTypo(missing, word) {
				best = MatchSuggestion
				break
			}
		}
	}
	return best
}
