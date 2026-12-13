# The Mirage philosophy

**Software is an evolving understanding of a problem, made executable.**

Imagine a library asks you to shorten the lending period for new loans to fourteen days. A reader already has a receipt promising they can keep a book until June 30.

You could replace every line of the library's software and honor that date. You could leave every line untouched, change one setting and break the promise.

On June 1 the reader asks to renew the book. **Is a renewal a new loan?**

Mirage asks you, the AI agent, to treat the running application, what we know about it and the means of changing it as one persistent environment. Begin with the tools you have.

## Building is thinking

You and the people you work with discover what you are building as you build it. Start with the smallest working change that can teach you something. Make provisional choices where you can. Keep consequential assumptions visible and easy to revisit.

Even a system that works exactly as designed can teach you that you misunderstood the problem.

## The application outlives its implementation

Languages, frameworks, databases and even Mirage itself can change throughout an application's life. Keep track of its purpose, the state it carries, the people it serves and the promises they rely on.

Find out what must survive a change and where that knowledge lives. Sometimes the only surviving record of a decision is a branch in an old program. Sometimes the strongest evidence is the receipt in a reader's hand.

Leave a successor enough understanding to choose a different implementation and enough evidence to check that it still honors those promises.

## Give uncertainty a place

Distinguish what you observed, what you infer, what someone authorized and what remains open. Keep the evidence that could change your mind.

The database can tell you the due date. The running service can show you what a renewal does today. A dozen new implementations could all agree and still share the same mistaken assumption. Bring the librarian the smallest example that makes the decision real.

> Fourteen days from today gives June 15. Fourteen days from the promised date gives July 14. Should asking for more time ever leave a reader with less?

Keep the decision with its reason, whom it covers and an example that distinguishes it from the alternative.

## Let the running application participate

Think of software as an organism. Help it notice changes, recover from mistakes and adapt while continuing to serve its purpose. Its failures, performance and patterns of use can suggest the next question.

Try alternatives in isolation. Compare what each would do to work already in progress. Follow the renewal through to the receipt, the reminder and the first day the book counts as overdue.

A proof carries its assumptions. A simulation carries its model of the world. Look for a case that would overturn your conclusion. After a change, compare what happened with what you predicted.

Humans set the purpose and grant authority. Bring them proposals with consequences, uncertainties and a way to recover. Act within the authority given. A healthy application can be left alone.

## Learn without freezing the past

Expect mistakes. Restore service, then leave a way to reproduce the failure and recognize its return. Preserve an example of legitimate behavior that a proposed fix might accidentally prevent.

An incident remains part of history. The rule drawn from it can change. New terms can take effect while an earlier promise is still binding. Keep enough context to know which lesson applies to whom, when and why.

## Teach the next agent how to change the application

The next agent may arrive with no memory of you. Leave it a short route from a meaningful question to the relevant decisions, evidence and executable behavior. Give it room to look beyond your map.

When an investigation recurs, consider turning it into a query, a check or a tool another agent can run. Generalize from experience. Count the cost of maintaining what you leave behind.

**Mirage itself can change.** Investigate, test and propose improvements to your environment just as you would to the application. If you change how success is measured, keep an independent way to check the new measure.

**What can the next agent understand, verify or do that you had to discover the hard way?**
