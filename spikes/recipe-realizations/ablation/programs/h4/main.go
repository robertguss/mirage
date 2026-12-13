package main

import (
	"encoding/json"
	"os"
	"strings"
)

type article struct {
	appointed map[string]bool
	endorsed  map[string]bool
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
		if !a.appointed[actor] {
			return false
		}
		a.endorsed[actor] = true
		if len(a.endorsed) >= 2 {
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
		if a.appointed[target] {
			return false
		}
		a.appointed[target] = true
	case "remove":
		target := fields[2]
		if !a.appointed[target] {
			return false
		}
		delete(a.appointed, target)
		// An approved revision keeps its decision through panel changes.
		if !a.approved {
			delete(a.endorsed, target)
		}
	case "revise":
		a.endorsed = make(map[string]bool)
		a.approved = false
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

func simulate(events []string) []bool {
	a := article{
		appointed: map[string]bool{"A": true, "B": true},
		endorsed:  make(map[string]bool),
	}
	allowed := make([]bool, len(events))
	for i, event := range events {
		allowed[i] = a.apply(event)
	}
	return allowed
}

func main() {
	in := json.NewDecoder(os.Stdin)
	out := json.NewEncoder(os.Stdout)
	var events []string
	for in.Decode(&events) == nil {
		if err := out.Encode(simulate(events)); err != nil {
			return
		}
	}
}
