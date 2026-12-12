import json
import sys


class Article:
    def __init__(self):
        self.appointed = {"A", "B"}
        self.endorsements = set()
        self.published = False

    def apply(self, event):
        if self.published:
            return False

        actor, action, *args = event.split()
        if action == "endorse":
            if actor not in self.appointed:
                return False
            self.endorsements.add(actor)
            return True

        if actor != "O":
            return False

        if action == "appoint":
            target = args[0]
            if target in self.appointed:
                return False
            self.appointed.add(target)
        elif action == "remove":
            target = args[0]
            if target not in self.appointed:
                return False
            self.appointed.remove(target)
            self.endorsements.discard(target)
        elif action == "revise":
            self.endorsements.clear()
        elif action == "publish":
            if len(self.endorsements) < 2:
                return False
            self.published = True
        return True


def main():
    for line in sys.stdin:
        article = Article()
        decisions = [article.apply(event) for event in json.loads(line)]
        print(json.dumps(decisions, separators=(",", ":")))


if __name__ == "__main__":
    main()
