package main

import (
	"encoding/json"
	"os"
	"strings"
)

type article struct {
	// Keys are the appointed reviewers. Each value records an endorsement
	// of the current revision during this appointment.
	reviewers map[string]bool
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
	input := json.NewDecoder(os.Stdin)
	output := json.NewEncoder(os.Stdout)
	for {
		var events []string
		if input.Decode(&events) != nil {
			return
		}
		current := article{reviewers: map[string]bool{"A": false, "B": false}}
		allowed := make([]bool, len(events))
		for i, event := range events {
			allowed[i] = current.apply(event)
		}
		if output.Encode(allowed) != nil {
			return
		}
	}
}
