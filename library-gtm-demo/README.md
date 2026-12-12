# GTM demo library

Go-to-market agents for the AI Canvas. The AI Assistant brings sales and marketing
objects into the conversation (contacts and companies from `contact-bio`, events and
flows from here), and you compose work by dropping one object on another.

Everything runs on sample data. Seat holds and Gong enrolments are simulated, and
offers are drafts for a person to send, so nothing leaves mas-lab.

## Apps

| App | Tools | What it does |
|---|---|---|
| `ticket-agent` (Event Tickets) | `find-events`, `hold-seats`, `draft-offer` | Finds hospitality events with Cisco seats, holds seats for a contact and drafts a free-ticket offer. |
| `gong-agent` (Gong Flows) | `list-flows`, `enroll-in-flow` | Lists Gong Engage flows and enrols a contact in one, such as a free trial. |

## Objects

`objects/*.yaml` turn tool results into canvas objects: `event` (find-events), `flow`
(list-flows), `offer` (draft-offer) and `enrollment` (enroll-in-flow). Each file maps
dotted paths in the tool's output to the object's id, title, subtitle and fields.

## Workflows

| Workflow | Start it with | Result |
|---|---|---|
| `find-events` | `/events Thursday Night Football in Minnesota` | Event tiles |
| `gong-flows` | `/flows free trial` | Flow tiles |
| `offer-event-tickets` | Drop a contact on an event | A seat hold and an offer draft |
| `enroll-in-gong-flow` | Drop a contact on a flow | An enrolment |

A drop workflow declares `accepts: {object: contact, onto: event}`; its steps read the
two objects as `{{ objects.subject }}` and `{{ objects.target }}`. Every step that runs
an agent waits for your approval first.
