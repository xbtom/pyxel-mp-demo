# Pyxel Multiplayer Demo

A minimal Pyxel platformer demo: move and jump around a small arena while
seeing other players in the same room. The Cloudflare Worker serves the
browser build and uses Durable Objects to relay player state.

## Requirements

- Python 3.12+
- [uv](https://docs.astral.sh/uv/)
- Node.js and npm
- A Cloudflare account for deployment

Install dependencies with:

```sh
uv sync
npm ci
```

## Run locally

Start the local Cloudflare Worker and browser app:

```sh
npm run dev
```

Open the URL printed by Wrangler. To use the desktop Pyxel client instead,
start it in another terminal while the Worker is running:

```sh
uv run pyxel run src/pyxel_mp_demo/main.py
```

Players using the same room name see each other. The browser defaults to
`lobby`; use `?room=NAME` in the URL to choose another room. Controls are
**A/D** or **Left/Right** to move, **W/Space/Up** to jump, and **S/Down** to
drop through one-way platforms.

Browser `Alt`+number shortcuts are kept out of Pyxel's built-in capture
shortcuts, so switching tabs will not download screenshots or GIFs.

## Deploy to Cloudflare

Authenticate Wrangler once, then deploy:

```sh
npx wrangler login
npm run deploy
```

For automatic deployments from GitHub, open your Worker in the Cloudflare
dashboard and go to **Settings > Build**. Set **Build command** to
`npm run build:web` and leave **Deploy command** as `npx wrangler deploy`.
Workers Builds does not read build commands from `wrangler.jsonc`. Its build
image provides Python and `uv`; the `.python-version` file selects Python 3.12.

The build creates `public/index.html` from the Pyxel app before Wrangler
deploys the page and WebSocket endpoint. The generated page loads the Pyxel Web
runtime from `kitao.dev`.

For Cloudflare Preview deployments, use `npx wrangler preview` as the Preview
command. The Wrangler configuration declares a Preview-specific Durable Object
binding so preview instances can use isolated room storage.

## Quality checks

```sh
npm run format
npm run lint
npm run typecheck
npm test
```

Ruff formats and lints Python. Prettier formats project configuration and
TypeScript. ESLint lints the Worker TypeScript, and Pyright checks Python using
standard type checking.
