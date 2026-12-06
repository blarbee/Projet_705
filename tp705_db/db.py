import os
from urllib.parse import quote_plus

from pymongo import MongoClient, ASCENDING, DESCENDING


def _mongo_url():
    mongo_url = os.environ.get("MONGO_URL")
    if mongo_url:
        return mongo_url

    username = os.environ.get("MONGO_ROOT_USERNAME", "root")
    password = os.environ.get("MONGO_ROOT_PASSWORD")
    if not password:
        raise RuntimeError(
            "Set MONGO_URL or MONGO_ROOT_PASSWORD before connecting to MongoDB"
        )

    return (
        f"mongodb://{quote_plus(username)}:{quote_plus(password)}"
        "@localhost:27017/?authSource=admin"
    )


MONGO_URL = _mongo_url()

client = MongoClient(MONGO_URL)
db = client["videotheque"]

movies = db["movies"]
users = db["users"]
counters = db["counters"]


def create_indexes():
    """Create the unique and compound indexes required by the database."""
    movies.create_index([("id", ASCENDING)], unique=True, sparse=True)
    movies.create_index([("id_film", ASCENDING)], unique=True, sparse=True)
    imdb_filter = {"imdb_id": {"$type": "string"}}
    movies.create_index(
        [("imdb_id", ASCENDING)],
        unique=True,
        name="imdb_id_string_unique",
        partialFilterExpression=imdb_filter,
    )
    if any(index["name"] == "imdb_id_1" for index in movies.list_indexes()):
        movies.drop_index("imdb_id_1")
    movies.create_index([("genres", ASCENDING), ("rating", DESCENDING)])  # for recommendations

    users.create_index([("id", ASCENDING)], unique=True)
    users.create_index([("login", ASCENDING)], unique=True)


def next_id(counter_name):
    """Returns a unique, increasing integer (1, 2, 3...) for a given collection.
    Example: next_id("movies") -> 1, then 2, then 3...
    $inc is atomic: even if two requests arrive at the same time, no duplicate."""
    doc = counters.find_one_and_update(
        {"_id": counter_name},
        {"$inc": {"value": 1}},
        upsert=True,
        return_document=True,
    )
    return doc["value"]