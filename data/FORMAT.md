# Data format

Plain text, one record per line. `python3 check.py FILE...` validates files.

## Catalog files (`catalogs/*.txt`, `heldout/*.txt`)

One file per made-up app.

    # Gym member management
    W CheckinChart: Member check-ins per day
    P CheckinChart.period: week, month, quarter
    P CheckinChart.style: line, bar
    W DuesTable: Members and what they owe, filterable by status
    P DuesTable.status: all, paid, overdue
    P DuesTable.limit: 3..20
    N CheckinChart||attendance
    N DuesTable|status=overdue|people behind on payments
    R add|CheckinChart|period=week|how busy have we been this week
    R add|DuesTable|status=overdue;limit=10|top 10 members who still owe us
    R remove|DuesTable||i dont need the dues list
    R change|CheckinChart|style=bar|show attendance as bars
    R bigger|it||make that one wider
    R add|?||show me our instagram followers
    R other|-||what should we charge for a day pass

- `W Name: about` is a widget. Names are CamelCase. `about` is one short plain sentence, as a developer would write it.
- `P Name.prop: a, b, c` lists allowed values. `P Name.prop: 3..20` is a whole-number range.
- `N Widget|props|phrase` is a noun phrase a user might call that widget (or that widget with those values).
- `R action|widget|props|text` is one whole request.
  - Actions: `add` (wants to see something, including questions the widget answers), `remove`, `bigger`, `smaller`, `first` (to the top), `last` (to the bottom), `change` (alter a widget already on screen), `other` (not something this screen can do: chit-chat, advice, business actions, why-questions, exports, theming).
  - Widget: a name; or several, best first, separated by commas, when the text truly fits more than one; `it` when the user points without naming ("make that bigger"); `?` when they ask for a widget this app doesn't have; `-` only with `other`.
  - Props: only what the text actually asks for, as `prop=value;prop=value`. Leave empty when nothing is implied. Range values are the number in the text.

## Shop files (`shop/*.txt`)

    action|target|text
