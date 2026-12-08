# Projet 705 – Vidéothèque

Three virtual machines, one folder each. The web interface never talks to the
database: everything goes through the API.

```
browser ──:80──▶ 10.11.3.50  proxyweb/   web interface (Flask + gunicorn)
                     │  HTTP :5000, header X-API-Key
                     ▼
                 10.11.3.51  tp705_api/  REST API (Flask + gunicorn)
                     │  MongoDB :27017, user "api" (readWrite on videotheque)
                     ▼
                 10.11.3.52  tp705_db/   MongoDB 7, volume tp705_db_mongo-data
```

## Layout on each machine

Every machine has a clone of this repository in `~/Projet_705` and only runs
its own folder. Secrets are in a `.env` file next to `docker-compose.yml`;
`.env` is never committed (see `.env.example` in each folder).

| Machine | Folder | `.env` |
|---|---|---|
| 10.11.3.50 | `proxyweb` | `API_URL`, `API_KEY`, `SECRET_KEY` |
| 10.11.3.51 | `tp705_api` | `MONGO_URL`, `API_KEY` |
| 10.11.3.52 | `tp705_db` | `MONGO_ROOT_USERNAME`, `MONGO_ROOT_PASSWORD` |

`API_KEY` must be the same on the web machine and on the API machine.

## Deploying a change

1. Commit and push from your development machine.
2. On each machine concerned:

   ```sh
   cd ~/Projet_705 && git pull
   cd <folder> && docker compose up -d --build
   ```

## First installation of a machine

```sh
git clone https://github.com/blarbee/Projet_705.git ~/Projet_705
cd ~/Projet_705/<folder>
cp .env.example .env    # then fill in the real values
chmod 600 .env
docker compose up -d --build
```

On the API machine, add the starter movies once:

```sh
docker compose exec api python seed.py
```

## Tests

```sh
cd tp705_api && python -m unittest tests.test_api
```
