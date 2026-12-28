# GRID / OHIO

Static website. No build step. Everything the site serves is in `public/`.

## 1. Put it on GitHub

1. Create an empty repository on GitHub.
2. Upload the contents of this folder (`public/`, `netlify.toml`, `wrangler.jsonc`, `package.json`, `README.md`, `.gitignore`) to the repository root, then commit.

## 2. Deploy on Netlify

1. In Netlify, open the project (or choose **Add new project → Import an existing project**).
2. Connect GitHub and pick the repository.
3. Settings come from `netlify.toml`: no build command, publish folder `public`. Click **Deploy**.

To use the existing `gridohio100` project, open it, go to **Project configuration → Build & deploy → Link repository**, and pick the repository.

## 3. Deploy on Cloudflare

1. In Cloudflare, go to **Workers & Pages → Create → Import a repository**, and pick the repository.
2. Project name: `gridohio100` (it must match `name` in `wrangler.jsonc`, or change both).
3. Build command: leave empty. Deploy command: `npx wrangler deploy`.
4. Click **Deploy**. `wrangler.jsonc` serves `public/` as static assets.

After this, every push to the main branch redeploys both sites.

## Run locally

`npm start`, then open http://127.0.0.1:4173. Opening `index.html` straight from disk does not work, because the page loads its data with `fetch`.

## Data

The site only loads the results in `public/data/`. Raw hourly PJM prices are not included, because PJM's data licence does not let non-members republish them. `research/README_annual_model.md` says how to download a copy to rerun the model. `verify_website.py` needs that file too.
