import argparse
import json
from itertools import product
from math import prod
from pathlib import Path


def fixed_policies(rules):
    choices = [sorted(actions) for row in rules for _, actions in sorted(row.items())]
    if prod(map(len, choices)) != 16:
        raise ValueError("Expected 16 policies for this experiment")
    for values in product(*choices):
        actions = iter(values)
        yield [{event: next(actions) for event in sorted(row)} for row in rules]


def rust_source(rules, policy):
    cases = []
    for i, row in enumerate(policy):
        for event, action in row.items():
            target = rules[i][event][action]
            if not (
                event.isascii()
                and event.isalpha()
                and action.isascii()
                and action.isalpha()
            ):
                raise ValueError("Expected alphabetic event and action names")
            if type(target) is not int or target not in range(len(rules)):
                raise ValueError("Unknown state")
            cases.append(f'        ({i}, "{event}") => ("{action}", {target}),')
    return (
        """use std::io::{self, BufRead};

fn step(state: usize, event: &str) -> (&'static str, usize) {
    match (state, event) {
"""
        + "\n".join(cases)
        + """
        _ => panic!("invalid input"),
    }
}

fn main() {
    for row in io::stdin().lock().lines() {
        let line = row.unwrap();
        let (state, event) = line.split_once(' ').unwrap();
        let (action, next) = step(state.parse().unwrap(), event);
        println!("{action} {next}");
    }
}
"""
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("checkpoint", type=Path)
    parser.add_argument("--policy", type=int, choices=range(16), default=5)
    args = parser.parse_args()
    rules = json.loads(args.checkpoint.read_text())["rules"]
    print(rust_source(rules, list(fixed_policies(rules))[args.policy]), end="")
