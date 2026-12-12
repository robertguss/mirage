package main

import (
	"encoding/json"
	"os"
	"strings"
)

type article struct {
	appointed map[string]bool
	endorsed  map[string]bool
	published bool
}

func (a *article) apply(event string) bool {
	if a.published {
		return false
	}

	words := strings.Fields(event)
	actor, action := words[0], words[1]
	if action == "endorse" {
		if !a.appointed[actor] {
			return false
		}
		a.endorsed[actor] = true
		return true
	}
	if actor != "O" {
		return false
	}

	switch action {
	case "appoint":
		target := words[2]
		if a.appointed[target] {
			return false
		}
		a.appointed[target] = true
	case "remove":
		target := words[2]
		if !a.appointed[target] {
			return false
		}
		// An endorsement stays with the revision after removal.
		delete(a.appointed, target)
	case "revise":
		a.endorsed = make(map[string]bool)
	case "publish":
		if len(a.endorsed) < 2 {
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
		if err := input.Decode(&events); err != nil {
			return
		}
		a := article{
			appointed: map[string]bool{"A": true, "B": true},
			endorsed:  make(map[string]bool),
		}
		allowed := make([]bool, len(events))
		for i, event := range events {
			allowed[i] = a.apply(event)
		}
		if err := output.Encode(allowed); err != nil {
			return
		}
	}
}
