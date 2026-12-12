package main

import (
	"encoding/json"
	"os"
	"strings"
)

func evaluate(events []string) []bool {
	appointed := map[string]bool{"A": true, "B": true}
	endorsed := make(map[string]bool)
	allowed := make([]bool, len(events))

	for i, event := range events {
		fields := strings.Fields(event)
		actor := fields[0]
		switch fields[1] {
		case "appoint":
			target := fields[2]
			if actor == "O" && !appointed[target] {
				appointed[target] = true
				allowed[i] = true
			}
		case "remove":
			target := fields[2]
			if actor == "O" && appointed[target] {
				// Example 3 keeps earlier endorsements valid after removal.
				delete(appointed, target)
				allowed[i] = true
			}
		case "endorse":
			if appointed[actor] {
				endorsed[actor] = true
				allowed[i] = true
			}
		case "revise":
			if actor == "O" {
				clear(endorsed)
				allowed[i] = true
			}
		case "publish":
			if actor == "O" && len(endorsed) >= 2 {
				allowed[i] = true
				return allowed // All remaining entries are already false.
			}
		}
	}
	return allowed
}

func main() {
	input := json.NewDecoder(os.Stdin)
	output := json.NewEncoder(os.Stdout)
	for {
		var events []string
		if input.Decode(&events) != nil {
			return
		}
		if err := output.Encode(evaluate(events)); err != nil {
			return
		}
	}
}
