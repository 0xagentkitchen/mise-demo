# Mise

A minimal weekly meal planner and grocery list web app. Plan your meals for the week, then get an auto-generated shopping list from the ingredients you've entered — no accounts, no cloud sync, no framework overhead. Just a FastAPI backend, a SQLite database, and vanilla HTML/CSS/JS.

Built as a living demo of [KitchenLoop](https://github.com/0xagentkitchen/kitchenloop) — an autonomous improvement loop that evolves this app iteration by iteration.

## Quick Start

```bash
pip install fastapi uvicorn httpx pytest ruff
make dev
```

Open http://localhost:8000 in your browser.

## Running Tests

```bash
make test        # full suite
make smoke       # smoke tests only (fast)
make lint        # ruff check + format check
```

## Running KitchenLoop Against This App

This repo is pre-configured with a `kitchenloop.yaml` tuned for the Mise app. To let the loop autonomously improve it:

```bash
# 1. Clone KitchenLoop (if you haven't already)
git clone https://github.com/0xagentkitchen/kitchenloop.git

# 2. From the mise-demo directory, run the init script to install scripts & skills
cd mise-demo
/path/to/kitchenloop/scripts/kitchenloop-init.sh

# 3. Run a single iteration
./scripts/kitchenloop/kitchenloop.sh 1

# 4. Or run 10 UI-driven iterations
./scripts/kitchenloop/kitchenloop.sh 10 --mode ui
```

Each iteration:
1. **Ideate** — the agent browses the running app and proposes one improvement
2. **Execute** — implements the feature or fix on a branch
3. **UAT** — a fresh agent verifies the change end-to-end
4. **Polish** — opens a PR; merges automatically if all gates pass

### Features the loop might discover and build:

- Mark shopping items as bought (checkbox state)
- Recipe library with search/filter
- Ingredient-based "what can I make?" suggestions
- Meal history + "cook again" shortcut
- Dietary tags (vegetarian, gluten-free)
- Per-person portions / serving size
- Cost tracking (price per ingredient)
- Export shopping list as clipboard text

Watch the [Issues](../../issues) and [Pull Requests](../../pulls) to see the loop in action.
