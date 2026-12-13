package main

import (
	"encoding/json"
	"os"
	"strings"
)

type article struct {
	// Keys are current appointees. Values record endorsements.
	reviewers map[string]bool
	approved  bool
	published bool
}

func (a *article) apply(event string) bool {
	if a.published {
		return false
	}

	fields := strings.Fields(event)
	actor, action := fields[0], fields[1]
	if action == "endorse" {
		if _, appointed := a.reviewers[actor]; !appointed {
			return false
		}
		a.reviewers[actor] = true
		// Approval belongs to the revision even if the panel later changes.
		for other, endorsed := range a.reviewers {
			if other != actor && endorsed {
				a.approved = true
				break
			}
		}
		return true
	}

	if actor != "O" {
		return false
	}
	switch action {
	case "appoint":
		target := fields[2]
		if _, appointed := a.reviewers[target]; appointed {
			return false
		}
		a.reviewers[target] = false
	case "remove":
		target := fields[2]
		if _, appointed := a.reviewers[target]; !appointed {
			return false
		}
		delete(a.reviewers, target)
	case "revise":
		a.approved = false
		for reviewer := range a.reviewers {
			a.reviewers[reviewer] = false
		}
	case "publish":
		if !a.approved {
			return false
		}
		a.published = true
	default:
		return false
	}
	return true
}

func main() {
	input := json.NewDecoder(os.Stdin)
	output := json.NewEncoder(os.Stdout)
	var events []string
	for input.Decode(&events) == nil {
		a := article{reviewers: map[string]bool{"A": false, "B": false}}
		allowed := make([]bool, len(events))
		for i, event := range events {
			allowed[i] = a.apply(event)
		}
		if err := output.Encode(allowed); err != nil {
			return
		}
	}
}
