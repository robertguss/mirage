package main

import (
	"encoding/json"
	"os"
	"strings"
)

type article struct {
	// Each appointed reviewer has one entry indicating whether they endorsed.
	reviewers map[string]bool
	published bool
}

func (a *article) apply(event string) bool {
	if a.published {
		return false
	}

	parts := strings.Fields(event)
	actor, action := parts[0], parts[1]
	if action == "endorse" {
		if _, appointed := a.reviewers[actor]; !appointed {
			return false
		}
		a.reviewers[actor] = true
		return true
	}

	if actor != "O" {
		return false
	}
	switch action {
	case "appoint":
		target := parts[2]
		if _, appointed := a.reviewers[target]; appointed {
			return false
		}
		a.reviewers[target] = false
	case "remove":
		target := parts[2]
		if _, appointed := a.reviewers[target]; !appointed {
			return false
		}
		delete(a.reviewers, target)
	case "revise":
		for reviewer := range a.reviewers {
			a.reviewers[reviewer] = false
		}
	case "publish":
		count := 0
		for _, endorsed := range a.reviewers {
			if endorsed {
				count++
			}
		}
		if count < 2 {
			return false
		}
		a.published = true
	default:
		return false
	}
	return true
}

func main() {
	in := json.NewDecoder(os.Stdin)
	out := json.NewEncoder(os.Stdout)
	var history []string
	for in.Decode(&history) == nil {
		a := article{reviewers: map[string]bool{"A": false, "B": false}}
		allowed := make([]bool, len(history))
		for i, event := range history {
			allowed[i] = a.apply(event)
		}
		if err := out.Encode(allowed); err != nil {
			return
		}
	}
}
