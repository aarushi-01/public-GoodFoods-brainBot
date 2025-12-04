# Link to Notion: 
https://www.notion.so/GoodFoods-Brain-Bot-3bab8c0216ad4fb0bfdbfa8103414438?source=copy_link

# Goal

Build **GoodFoods BrainBot** – an AI “reservation brain” for a multi-branch restaurant chain, available via **WhatsApp Chat**, that can:

- Handle discovery, bookings, waitlists and changes across all branches
- Understand natural language and ambiguous requests
- Learn and remember user preferences over time
- Help the business improve seat utilisation across branches, predict peak load and recommend best options to user

Not just a chat interface, but a **decision-making orchestration layer** that talks to real systems (database, stats, tools) and behaves like a smart, evolving brain, not a scripted bot.

---

## Long Term Goal

- Become the **primary interface** for reservations across all channels (WhatsApp first, others later).
- Act as a **unified orchestration layer** across all branches: recommend the best branch, manage dynamic waitlists, and rebalance load instead of doing dumb “branch-wise” booking.
- Maintain **long-term memory per guest** (phone-linked) for cuisine, branch preferences, veg/non-veg, time-of-day patterns, etc., and use it in every interaction.
- Provide **operational intelligence**: peak time predictions, branch load view, no-show probability signals that inform staffing and marketing decisions.

---

## Success Criteria

### What will make this bot successful

**For end customers (on WhatsApp):**

- Can complete a reservation or join waitlist in **≤ 3 messages** 80% of the time.
- **< 5%** of conversations need human override for standard flows (find → book → modify → cancel).
- Average user rating / feedback of **4.5+ / 5** for ease-of-use and clarity, hence more user to customer conversion.

**For the restaurant chain:**

- **+10–15% improvement** in seat utilisation during peak slots through better branch recommendations and waitlist orchestration.
- **Reduction in phone calls** to branches for reservations.
- Measurable **reduction in no-shows / last-minute cancellations.**
- Ops team actually trusts BrainBot outputs (recommendations + availability) enough to use it as a **single source of truth**.

---

# Use case

GoodFoods BrainBot is a WhatsApp first reservation assistant for a growing multi-location restaurant chain. Customers simply message the restaurant’s WhatsApp number (“Need a table for 4 at 8pm near Indiranagar”) and the bot does the rest. It searches all branches, checks real-time capacity and predicted wait times, then recommends the best options, books tables, or manages waitlists. Over time, it learns each customer’s preferences (veg, favourite cuisines, preferred branches) and uses this memory to personalise suggestions. For the business, it centralises reservations, smooths cross-branch load, and provides insight into peak hours, no-shows and guest behaviour, all through a familiar messaging channel.

---

## Key Steps (Bot flow)

**End-user facing flow (what the customer experiences on WhatsApp):**

1. **Greeting & intent capture**
    - User sends any natural message:
        - “Need a table for 4 tonight at 8 near Indiranagar”
        - “Book something nice for a date”
    - Bot recognises intent (search / book / modify / cancel / ask peak-time info).
2. **Clarification (if needed)**
    - Bot asks 1–2 short questions to fill missing slots:
        - “For what time exactly?”
        - “Which city?”
        - “For how many people”
3. **Smart search & recommendation**
    - Bot searches all branches using:
        - Party size, time, city
        - Live occupancy and branch capacity
        - Vector search on “vibes” (cozy, family-friendly, outdoor, etc.)
        - User’s historical preferences (cuisines, favourite branches)
    - Bot presents 2–3 best options with clear choices:
        - “Option 1: Spice Garden – Indiranagar (North Indian, veg-friendly, no wait)”
        - “Option 2: Curry Leaf – Koramangala (15 min wait, outdoor seating)”
4. **Booking / waitlist confirmation**
    - User picks an option (e.g. “Option 1”) or says “nearest” / “fastest seating”.
    - Bot checks availability in detail, creates reservation or adds to waitlist.
    - Bot confirms with booking details:
        - Branch, time, party size, name, phone, any special requests.
5. **Session memory within conversation**
    - During the chat, bot remembers context:
        - If user has already said “we are 4 people” it doesn’t ask again.
        - Maintains state across turns: search → choose → confirm → modify.
6. **Long-term memory for future visits**
    - Bot stores preferences with phone number: veg, preferred cuisines, branches, usual time.
    - Next time user says “Same as last time for 2 at 8pm,” bot knows what to suggest and where.
7. **Support flows**
    - Modify/cancel a booking: “Change it to 9pm” / “Cancel my table today.”
    - Ask about **peak times**: “When is it usually very busy at the Indiranagar branch?”
    - Bot responds using historical stats and wait time predictions.

---

## State Transition Diagram

```mermaid
stateDiagram-v2

    [*] --> AwaitingMessage

    AwaitingMessage --> UnderstandingIntent: User sends message

    UnderstandingIntent --> NeedMoreInfo: Missing details
    UnderstandingIntent --> SearchingRestaurants: Intent = find restaurant
    UnderstandingIntent --> CheckingAvailability: Intent = check availability
    UnderstandingIntent --> BookingReservation: Intent = book table
    UnderstandingIntent --> AddingWaitlist: No availability

    NeedMoreInfo --> AwaitingClarification: Bot asks clarifying question
    AwaitingClarification --> UnderstandingIntent: User clarifies

    SearchingRestaurants --> PresentingOptions: Results found
    SearchingRestaurants --> NoOptions: No results

    CheckingAvailability --> PresentingAvailability

    BookingReservation --> ConfirmingReservation
    AddingWaitlist --> ConfirmingWaitlist

    PresentingOptions --> AwaitingMessage
    PresentingAvailability --> AwaitingMessage
    ConfirmingReservation --> AwaitingMessage
    ConfirmingWaitlist --> AwaitingMessage
    NoOptions --> AwaitingMessage

```

---

# Bot Features

### Key specifications that the customer cares about

- **Fast, frictionless on WhatsApp** – no app download, no login UI.
- **Understands natural language** (“best rated restaurant for a date”, “family dinner near me”).
- **Personalised suggestions** based on past visits & saved preferences.
- **Transparent information**: shows estimated wait times, peak hours, and alternatives.
- **Multi-branch smartness**: doesn’t force user to pick a branch; suggests best-fit across the whole chain.
- **Human-like continuity**: remembers details within the conversation and across visits.

---

### KBs

- Structured “KB” is primarily in the **database**:
    - Restaurant → Branch → Table hierarchy
    - Cuisines, features (bar, outdoor, kid-friendly), opening hours
    - Branch occupancy history & BranchHourlyStats for peak-time insights
- Small textual policies (e.g., cancellation rules, special events) can be stored as short knowledge snippets or configs, not full RAG.

---

### Does it need Tools?

**Yes – absolutely.**

This is the core of the “Brain not just Bot” approach.

Tools (implemented as MCP-style functions) include:

- `search_restaurants` – find branches by capacity, time, city, cuisine, vibes (vector search).
- `check_availability` – fine-grained capacity check and wait-time estimate.
- `create_reservation` – write reservation to DB with branch, time, party size, channel.
- `add_to_waitlist` – dynamic waitlist management with position and estimated wait.
- `get_peak_times` – expose peak hours from historical stats.
- `get_user_profile` / `update_user_profile` – read/write preference memory.

The LLM only **decides when and how to call these tools**; it doesn’t “hallucinate” availability.

---

### Which Languages

- **Phase 1:** English (primary).
- **Phase 2 (planned):** Hinglish / simple Hindi/Indic language support for essential flows (search + booking).
- The design is model-agnostic; language support is mainly driven by the underlying LLM.

---

### Any new features asked for?

- **Dynamic waitlist & probability-based load view** (not just “full/available”).
- **Personalised recommendations** using long-term memory and embeddings.
- **Peak time explanation** (“Saturday 8–10pm is usually very busy, expect 30–40 min wait”).
- **WhatsApp-first experience** with robust session memory.

---

### Color Green, Yellow, Red (basis difficulty)

From an implementation difficulty & risk perspective:

- 🟢 **Green (Straightforward):**
    - Basic search + booking + waitlist flows via tools
    - Session memory within a conversation
    - Standard Twilio WhatsApp integration
    - Basic English language support
- 🟡 **Yellow (Medium complexity):**
    - Personalized scoring using user preferences
    - Vector-based “vibe” search with embeddings
    - Peak time prediction from historical stats
    - Observability (logging, rate limiting, Twilio signature validation)
- 🔴 **Red (Higher complexity / future):**
    - Multi-language, high-quality Hindi/Hinglish with robust tool calling
    - Deep dynamic overbooking / capacity optimisation with real-time feedback loops
    - High-availability, multi-instance deployment with Redis-backed sessions and rate limiting
    - LLM-provider failover (e.g. automatically switching models if one is down)

---

### What integrations are needed

- **Twilio WhatsApp API** – messaging channel for users.
- **PostgreSQL + pgvector** – reservations DB, branch data, embeddings.
- **LLM provider (current: meta-llama/Llama-3.1-8B via Hugging Face / endpoint)** – conversational brain and tool planner.
- **Embedding API / service** – seed and update restaurant and user preference embeddings.
- Infrastructure optional integrations (future):
    - Redis for distributed sessions and rate limiting.
    - Monitoring/logging stack (CloudWatch / ELK / etc.) for production.

---

# Scale up / Rollout Strategy

1. **Internal Pilot (single city, few branches)**
    - Enable BrainBot for employees / friends and a small subset of real customers.
    - Collect qualitative feedback (confusing moments, weird replies).
    - Validate core flows: search → recommend → book → modify → cancel.
2. **Soft Launch (5–10 branches)**
    - Promote WhatsApp booking alongside phone bookings.
    - Track metrics:
        - % reservations via WhatsApp,
        - Avg messages per completed booking,
        - Drop-off rates,
        - Time to complete booking.
3. **Feedback-driven tuning**
    - Prompt tweaks and heuristic adjustments for:
        - Over-aggressive tool calling
        - Bad recommendations under edge cases (large parties, very late times)
    - Improve fallback behaviour when SLM or tool fails (graceful responses).
4. **Gradual chain-wide rollout**
    - Onboard more branches city-wise.
    - Introduce limited-time offers to encourage WhatsApp usage (“Get priority seating if you book via WhatsApp BrainBot”).
5. **Ongoing optimisation**
    - Use data to refine:
        - Peak time predictions
        - Personalization scores
    - Consider multi-language and advanced analytics after English experience is stable.

---

# Key Challenges

- **LLM tool-calling reliability**
    - Ensuring Llama consistently outputs *pure JSON* for tool calls without extra text.
    - Requires careful prompt design, examples, and robust JSON parsing with fallbacks.
- **External API & infra fragility**
    - Model provider changes (like the Hugging Face free inference deprecation we already hit).
    - Need a pluggable LLM client so we can swap providers without rewriting business logic.
- **Ambiguous and messy user input**
    - Users may say “evening”, “after office”, “same as last time” without structured details.
    - Spelling mistakes in filter params
    - Bot must ask minimal, smart clarifying questions while not being annoying.
- **Real-world capacity & peak time modelling**
    - Turning raw reservation data into reliable occupancy & wait-time predictions.
    - Handling special days (festivals, holidays) where usual patterns break.
- **Scalability of memory & sessions**
    - Moving from in-memory sessions to Redis or DB-backed store for multi-instance deployments.
    - Keeping per-user long-term memory up to date without making every request heavy.
- **Safety & guardrails**
    - Preventing confusing or over-confident answers when data is missing or systems are down.
    - Ensuring we don’t expose internal errors to users and always respond with polite, helpful fallbacks.