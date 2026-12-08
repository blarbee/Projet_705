# Projet 705 – Vidéothèque

Une vidéothèque en ligne répartie sur trois machines virtuelles : une interface
web, une API REST et une base MongoDB. Chaque machine fait tourner un seul
service dans Docker.

```
 navigateur
     │ HTTP :80
     ▼
 10.11.3.50  proxyweb/    interface web (Flask + gunicorn)
     │ HTTP :5000 — clé X-API-Key + jeton de l'utilisateur connecté
     ▼
 10.11.3.51  tp705_api/   API REST (Flask + gunicorn)  ───▶ www.omdbapi.com
     │ MongoDB :27017 — utilisateur « api »                (import des films)
     ▼
 10.11.3.52  tp705_db/    MongoDB 7 (base « videotheque »)
```

- L'interface ne parle jamais à la base : toutes les données passent par l'API.
- Seule l'API connaît le mot de passe de la base et la clé OMDb.
- Les secrets sont dans un fichier `.env` sur chaque machine, jamais dans git.

## Fonctionnalités

**Pour tous les visiteurs**

- **Catalogue classé par genre** : la page d'accueil affiche une rangée par
  genre, en ordre alphabétique, avec le nombre de films. Dans chaque rangée,
  les films sont classés par titre et défilent horizontalement.
  - Un film qui a plusieurs genres apparaît dans chacune de ses rangées.
  - Les films sans genre sont regroupés dans une rangée « Other », placée en
    dernier.
- **Recherche** par titre, réalisateur ou acteur ; les résultats sont classés
  par genre de la même façon.
- **Fiche de chaque film** : affiche, année, durée, note, réalisateur, genres,
  acteurs et résumé.

**Pour les utilisateurs connectés**

- Inscription avec un **login** unique et un **nom d'affichage** libre.
- **Favoris** : ajouter ou retirer un film depuis sa fiche ; la liste est
  visible dans le profil.

**Pour les administrateurs** (bouton **Manage users & movies**)

- Ajouter, modifier et supprimer des films.
- **Importer des films depuis OMDb** (recherche avec affiches) et mettre à jour
  un film existant avec le bouton **Refresh**.
- Nommer ou retirer des administrateurs, supprimer des comptes.

---

## Sommaire

1. [Prérequis](#1-prérequis)
2. [Installation de la base (10.11.3.52)](#2-installation-de-la-base-1011352)
3. [Installation de l'API (10.11.3.51)](#3-installation-de-lapi-1011351)
4. [Installation de l'interface web (10.11.3.50)](#4-installation-de-linterface-web-1011350)
5. [Premier compte administrateur](#5-premier-compte-administrateur)
6. [Vérifier que tout fonctionne](#6-vérifier-que-tout-fonctionne)
7. [Mettre à jour l'application](#7-mettre-à-jour-lapplication)
8. [Commandes utiles](#8-commandes-utiles)
9. [Dépannage](#9-dépannage)
10. [Référence](#10-référence)

---

## 1. Prérequis

Sur **chacune des trois machines** (Ubuntu 24.04) :

```sh
sudo apt update
sudo apt install -y git docker.io docker-compose-v2
sudo usermod -aG docker $USER     # puis se déconnecter et se reconnecter
docker compose version            # doit afficher « Docker Compose version 2.x »
```

Puis cloner le dépôt :

```sh
git clone https://github.com/blarbee/Projet_705.git ~/Projet_705
```

Les machines doivent pouvoir se joindre sur le réseau :

| De | Vers | Port |
|---|---|---|
| navigateurs | 10.11.3.50 | 80 |
| 10.11.3.50 | 10.11.3.51 | 5000 |
| 10.11.3.51 | 10.11.3.52 | 27017 |
| 10.11.3.51 | Internet (www.omdbapi.com) | 443 |

Pour générer les secrets demandés plus bas :

```sh
openssl rand -hex 32
```

> Installez les machines **dans l'ordre** : la base, puis l'API, puis l'interface.

---

## 2. Installation de la base (10.11.3.52)

```sh
cd ~/Projet_705/tp705_db
cp .env.example .env
chmod 600 .env
nano .env
```

Contenu de `.env` :

```ini
MONGO_ROOT_USERNAME=root
MONGO_ROOT_PASSWORD=<un secret généré avec openssl rand -hex 32>
```

Démarrer MongoDB :

```sh
docker compose up -d
```

Créer l'utilisateur **`api`**, qui n'a accès qu'à la base `videotheque`.
L'API l'utilise à la place du compte root.

```sh
API_DB_PASSWORD=$(openssl rand -hex 24)
docker compose exec -T -e PW="$API_DB_PASSWORD" mongo sh -c 'mongosh -quiet \
  -u "$MONGO_INITDB_ROOT_USERNAME" -p "$MONGO_INITDB_ROOT_PASSWORD" --authenticationDatabase admin admin \
  --eval "db.createUser({user: \"api\", pwd: process.env.PW, roles: [{role: \"readWrite\", db: \"videotheque\"}]})"'
echo "$API_DB_PASSWORD"    # à recopier dans le .env de l'API (étape 3)
```

Les données sont stockées dans le volume Docker `tp705_db_mongo-data` : elles
survivent aux redémarrages et aux mises à jour du conteneur.

---

## 3. Installation de l'API (10.11.3.51)

```sh
cd ~/Projet_705/tp705_api
cp .env.example .env
chmod 600 .env
nano .env
```

Contenu de `.env` :

```ini
MONGO_URL=mongodb://api:<mot de passe de l'utilisateur api>@10.11.3.52:27017/
API_KEY=<un secret généré>
TOKEN_SECRET=<un autre secret généré>
OMDB_KEY=<votre clé OMDb>
```

| Variable | Rôle |
|---|---|
| `MONGO_URL` | Connexion à MongoDB avec l'utilisateur `api` créé à l'étape 2 |
| `API_KEY` | Clé que l'interface doit envoyer à chaque appel. **Même valeur** que dans le `.env` de l'interface |
| `TOKEN_SECRET` | Signe les jetons de connexion des utilisateurs. Connu de l'API seulement |
| `OMDB_KEY` | Facultatif : permet d'importer des films depuis OMDb |

**Clé OMDb** : la demander gratuitement sur <https://www.omdbapi.com/apikey.aspx>
(1 000 requêtes par jour), puis cliquer sur le lien d'activation reçu par
e-mail. La clé fait 8 caractères, par exemple `1a2b3c4d`.

Démarrer l'API puis ajouter les trois films de départ :

```sh
docker compose up -d --build
docker compose exec api python seed.py
```

---

## 4. Installation de l'interface web (10.11.3.50)

```sh
cd ~/Projet_705/proxyweb
cp .env.example .env
chmod 600 .env
nano .env
```

Contenu de `.env` :

```ini
API_URL=http://10.11.3.51:5000
API_KEY=<la même valeur que dans le .env de l'API>
SECRET_KEY=<un secret généré>
```

`SECRET_KEY` signe les cookies de session. Si elle change, tous les
utilisateurs sont déconnectés.

Démarrer l'interface :

```sh
docker compose up -d --build
```

Le site est disponible sur <http://10.11.3.50/>.

---

## 5. Premier compte administrateur

1. Créer un compte depuis le site : **Sign up**.
   - **Login** : identifiant de connexion, unique, 3 à 30 caractères
     (lettres, chiffres, `.`, `_`, `-`), sans distinction majuscules/minuscules.
   - **Display name** : nom affiché sur le site, facultatif, pas forcément unique.
2. Le passer administrateur, sur **10.11.3.52** (remplacer `monlogin`) :

   ```sh
   cd ~/Projet_705/tp705_db
   docker compose exec mongo sh -c 'mongosh -quiet \
     -u "$MONGO_INITDB_ROOT_USERNAME" -p "$MONGO_INITDB_ROOT_PASSWORD" --authenticationDatabase admin videotheque \
     --eval "db.users.updateOne({login: \"monlogin\"}, {\$set: {role: \"admin\"}})"'
   ```

3. Recharger la page : le bouton **Manage users & movies** apparaît dans
   l'en-tête. Les administrateurs suivants peuvent ensuite être nommés depuis
   cette page (**Make admin**).

---

## 6. Vérifier que tout fonctionne

Depuis **10.11.3.50** :

```sh
curl http://10.11.3.51:5000/health     # {"status":"ok"} : l'API et la base répondent
curl -I http://10.11.3.50/             # HTTP/1.1 200 OK
```

Puis, sur le site avec le compte administrateur :

1. **Manage users & movies → Import from OMDb** : chercher un titre et l'importer.
2. Pour les trois films de départ, cliquer sur **Refresh** : ils récupèrent
   leurs vraies affiches et informations depuis OMDb.
3. Revenir sur la page d'accueil : les films sont classés en une rangée par
   genre, et un film importé apparaît dans la rangée de chacun de ses genres.
4. Ouvrir la fiche d'un film et cliquer sur **♡ Add to favorites**, puis
   vérifier qu'il apparaît dans **Profile**.

---

## 7. Mettre à jour l'application

1. Sur la machine de développement : modifier, commiter, puis `git push`.
2. Sur chaque machine concernée :

   ```sh
   cd ~/Projet_705 && git pull
   cd <dossier de la machine> && docker compose up -d --build
   ```

Le code est copié dans l'image Docker : une modification n'est prise en compte
qu'après `docker compose up -d --build`.

Après une modification d'un `.env`, `docker compose up -d` suffit : Docker
recrée le conteneur avec les nouvelles valeurs.

> Chaque `.env` se modifie **sur la machine qui fait tourner le service** :
> `proxyweb/.env` sur .50, `tp705_api/.env` sur .51, `tp705_db/.env` sur .52.

---

## 8. Commandes utiles

À lancer dans le dossier du service (`proxyweb`, `tp705_api` ou `tp705_db`) :

| Commande | Effet |
|---|---|
| `docker compose ps` | État du conteneur |
| `docker compose logs -f` | Journaux en direct (Ctrl+C pour quitter) |
| `docker compose restart` | Redémarrer le service |
| `docker compose down` | Arrêter le service (les données Mongo sont conservées) |
| `docker compose up -d --build` | Reconstruire et démarrer |

Lancer les tests de l'API (sur n'importe quelle machine avec Docker) :

```sh
cd ~/Projet_705/tp705_api
docker run --rm -e PYTHONDONTWRITEBYTECODE=1 -v "$PWD":/src -w /src python:3.12-slim \
  sh -c "pip install -q -r requirements.txt && python -m unittest tests.test_api"
```

Sauvegarder la base (sur 10.11.3.52) :

```sh
cd ~/Projet_705/tp705_db
docker compose exec -T mongo sh -c 'mongodump --archive --gzip \
  -u "$MONGO_INITDB_ROOT_USERNAME" -p "$MONGO_INITDB_ROOT_PASSWORD" --authenticationDatabase admin \
  --db videotheque' > videotheque-$(date +%F).archive.gz
```

---

## 9. Dépannage

| Symptôme | Cause probable | Solution |
|---|---|---|
| Le site affiche « Error 503 – The API is unreachable » | L'API est arrêtée ou injoignable | Sur .51 : `docker compose ps` et `docker compose logs`. Vérifier `API_URL` sur .50 |
| `/health` répond « Database unavailable » | MongoDB arrêté, injoignable ou mauvais mot de passe | Sur .52 : `docker compose ps`. Vérifier `MONGO_URL` sur .51 |
| « Invalid or missing API key » | `API_KEY` différente entre .50 et .51 | Mettre la même valeur, puis `docker compose up -d` sur les deux |
| « OMDb: Invalid API key! » | Clé OMDb fausse ou pas activée | Vérifier la clé (8 caractères) et cliquer sur le lien d'activation de l'e-mail |
| « OMDb is not configured » | `OMDB_KEY` absente du `.env` de .51 | L'ajouter puis `docker compose up -d` |
| « Invalid form token » (erreur 400) | Page ouverte depuis longtemps ou cookie expiré | Recharger la page et recommencer |
| Le bouton Manage n'apparaît pas | Le compte n'est pas administrateur | Voir l'étape 5 |
| Deux rangées pour le même genre (ex. « Sci-Fi » et « Science-fiction ») | Les genres viennent tels quels des films, et deux films utilisent deux noms différents | Modifier le genre de l'un des films (**Edit**) ou le mettre à jour depuis OMDb (**Refresh**) |
| Un film est dans la rangée « Other » | Le film n'a aucun genre | Lui ajouter un genre (**Edit**) ou le mettre à jour depuis OMDb (**Refresh**) |
| Tout le monde est déconnecté | `SECRET_KEY` ou `TOKEN_SECRET` a changé | Normal : se reconnecter |

---

## 10. Référence

### Organisation du dépôt

```
Projet_705/
├── proxyweb/            interface web (10.11.3.50)
│   ├── app.py           pages, formulaires, appels à l'API, classement par genre
│   ├── templates/       pages HTML (Jinja)
│   ├── Dockerfile
│   ├── docker-compose.yml
│   └── .env.example
├── tp705_api/           API REST (10.11.3.51)
│   ├── app.py           routes de l'API
│   ├── db.py            connexion MongoDB, index, compteurs d'identifiants
│   ├── seed.py          trois films de départ
│   ├── tests/           tests unitaires
│   ├── Dockerfile
│   ├── docker-compose.yml
│   └── .env.example
└── tp705_db/            MongoDB (10.11.3.52)
    ├── docker-compose.yml
    └── .env.example
```

### Sécurité

- **Clé d'API** (`X-API-Key`) : seule l'interface peut appeler l'API.
- **Jeton de connexion** (`Authorization: Bearer …`) : à la connexion, l'API
  renvoie un jeton signé avec `TOKEN_SECRET`, valable 12 heures. Le rôle est
  relu dans la base à chaque requête : un changement de rôle s'applique tout
  de suite.
- **Mots de passe** : stockés hachés (werkzeug), jamais renvoyés par l'API.
- **Formulaires** : protégés contre le CSRF par un jeton propre à la session.
- **Base** : l'API utilise l'utilisateur `api`, limité à la base `videotheque`.
- Le site est en **HTTP** (pas de certificat) : à n'utiliser que sur le réseau
  du projet.

### Routes de l'API

Toutes les routes sauf `/health` demandent l'en-tête `X-API-Key`.
« Connecté » : jeton de l'utilisateur. « Admin » : jeton d'un administrateur.

| Méthode | Route | Accès | Rôle |
|---|---|---|---|
| GET | `/health` | libre | État de l'API et de la base |
| POST | `/api/v1/auth/signup` | clé | Créer un compte (`login`, `username`, `password`) |
| POST | `/api/v1/auth/login` | clé | Se connecter, renvoie le jeton |
| GET | `/api/v1/auth/me` | connecté | Compte de l'utilisateur connecté |
| GET | `/api/v1/users` | admin | Liste des comptes |
| GET | `/api/v1/users/<id>` | soi-même ou admin | Un compte |
| PATCH | `/api/v1/users/<id>` | admin | Changer le rôle (`admin` / `subscriber`) |
| DELETE | `/api/v1/users/<id>` | admin | Supprimer un compte |
| PUT | `/api/v1/users/<id>/favorites/<film>` | soi-même ou admin | Ajouter un favori |
| DELETE | `/api/v1/users/<id>/favorites/<film>` | soi-même ou admin | Retirer un favori |
| GET | `/api/v1/movies?q=&genre=&year=` | clé | Liste et recherche de films |
| GET | `/api/v1/movies/<id>` | clé | Un film |
| POST | `/api/v1/movies` | admin | Ajouter un film |
| PATCH | `/api/v1/movies/<id>` | admin | Modifier un film |
| DELETE | `/api/v1/movies/<id>` | admin | Supprimer un film |
| GET | `/api/v1/omdb/search?q=` | admin | Chercher un film sur OMDb |
| POST | `/api/v1/movies/import` | admin | Importer un film OMDb (`imdb_id`) |
| POST | `/api/v1/movies/<id>/refresh` | admin | Mettre à jour un film depuis OMDb |
| GET | `/api/v1/catalog` | clé | Nouveautés, mieux notés, films par genre |

Les erreurs ont toujours la forme `{"error": "message", "code": 404}`.

### Modèle de données (base `videotheque`)

**movies**

```json
{
  "id": 1, "id_film": "1", "imdb_id": "tt1375666",
  "title": "Inception", "date": 2010, "duration_min": 148,
  "genres": ["Action", "Adventure", "Sci-Fi"],
  "director": "Christopher Nolan",
  "cast": ["Leonardo DiCaprio", "Joseph Gordon-Levitt"],
  "rating": 4.4,
  "synopsis": "A thief who steals corporate secrets…",
  "poster_url": "https://m.media-amazon.com/…jpg",
  "date_added": "2026-12-08"
}
```

`rating` est sur 5 (la note IMDb sur 10 divisée par 2). `imdb_id` est unique.

**users**

```json
{
  "id": 2, "login": "admin", "username": "Admin",
  "password_hash": "scrypt:…", "role": "admin",
  "playlists": [{"name": "Liked Movies", "movies": [1, 3]}],
  "history": [], "ratings": {}, "signup_date": "2026-12-08"
}
```

`login` est unique et en minuscules. `playlists[].movies` contient les `id`
des films.

**counters** : un compteur par collection (`movies`, `users`) pour attribuer
des identifiants croissants sans doublon.
