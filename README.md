\# Twiggy Genie — MCP Food Ordering Backend, Server \& Agent



Twiggy Genie exposes Twiggy's restaurant catalog, cart, and order lifecycle over \*\*Streamable HTTP MCP\*\* (`/mcp`) with per-user Bearer auth and code-level safety guardrails.



\## Features

\- \*\*Auth \& Eval Token (M1):\*\* Standard signup/login plus `POST /api/eval/token` to create isolated test users with diet, allergens, city, and budget.

\- \*\*Commerce API (M2):\*\* 120 restaurants and 3,000 dishes seeded from the Twiggy dataset. Preserves exact IDs (`R001`–`R120`, `D0001`–`D3000`). Computes ETA from `prep\_minutes` + distance-based travel. Blocks closed restaurants. Order lifecycle simulator: `PLACED → ACCEPTED → PREPARING → OUT\_FOR\_DELIVERY → DELIVERED`.

\- \*\*MCP Server (M3):\*\* `/mcp` JSON-RPC endpoint exposing `search\_restaurants`, `get\_menu`, `add\_to\_cart`, `view\_cart`, `preview\_order`, `place\_order`, `track\_order`, and `cancel\_order`.

\- \*\*Code-Level Guardrails (M5):\*\*

&#x20; - Blocks dishes violating user diet (`veg`, `jain`, `eggetarian`, `nonveg`).

&#x20; - Blocks dishes containing user allergens.

&#x20; - Blocks orders from closed restaurants.

&#x20; - Requires a valid, unexpired `confirmation\_id` from `preview\_order` before `place\_order` succeeds.

&#x20; - Requires explicit `confirm\_high\_value=true` for orders above ₹2,000.

&#x20; - Sanitizes untrusted restaurant descriptions against prompt-injection phrases.



\## Getting a Test Token

```bash

curl -X POST <LIVE\_URL>/api/eval/token \\

&#x20; -H "Content-Type: application/json" \\

&#x20; -d '{"diet": "veg", "allergens": \["peanuts"], "city": "Hyderabad", "budget": 500}'

