package main

import (
	"encoding/json"
	"os"
	"strings"
)

type article struct {
	// Keys are current reviewers. A true value marks an endorsement.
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

		// Approval belongs to the revision even if the panel changes later.
		count := 0
		for _, endorsed := range a.reviewers {
			if endorsed {
				count++
			}
		}
		if count >= 2 {
			a.approved = true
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
	in := json.NewDecoder(os.Stdin)
	out := json.NewEncoder(os.Stdout)
	for {
		var events []string
		if err := in.Decode(&events); err != nil {
			return
		}
		a := article{reviewers: map[string]bool{"A": false, "B": false}}
		allowed := make([]bool, len(events))
		for i, event := range events {
			allowed[i] = a.apply(event)
		}
		if err := out.Encode(allowed); err != nil {
			return
		}
	}
}
