import { createInterface } from 'node:readline';

function evaluate(history) {
  const appointed = new Set(['A', 'B']);
  const endorsements = new Set();
  let published = false;

  return history.map(event => {
    if (published) return false;
    const [actor, action, target] = event.split(' ');

    if (action === 'endorse') {
      if (!appointed.has(actor)) return false;
      endorsements.add(actor);
      return true;
    }

    if (actor !== 'O') return false;
    switch (action) {
      case 'appoint':
        if (appointed.has(target)) return false;
        appointed.add(target);
        return true;
      case 'remove':
        if (!appointed.delete(target)) return false;
        // Endorsements expire with the appointment, even if renewed later.
        endorsements.delete(target);
        return true;
      case 'revise':
        endorsements.clear();
        return true;
      case 'publish':
        if (endorsements.size < 2) return false;
        published = true;
        return true;
    }
  });
}

const lines = createInterface({ input: process.stdin, crlfDelay: Infinity });
for await (const line of lines) {
  console.log(JSON.stringify(evaluate(JSON.parse(line))));
}
