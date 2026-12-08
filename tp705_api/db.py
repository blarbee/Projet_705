import os
from pymongo import MongoClient, ASCENDING, DESCENDING

# Reads the connection URL from the environment variable (see docker-compose.yml and .env)
MONGO_URL = os.environ.get("MONGO_URL", "mongodb://10.11.3.52:27017/")

client = MongoClient(MONGO_URL, serverSelectionTimeoutMS=5000)
db = client["videotheque"]

movies = db["movies"]
users = db["users"]
counters = db["counters"]


def create_indexes():
    """Creates the unique and compound indexes described in the spec.
    Call this once when the API starts."""
    movies.create_index([("id", ASCENDING)], unique=True, sparse=True)
    movies.create_index([("id_film", ASCENDING)], unique=True, sparse=True)
    movies.create_index([("imdb_id", ASCENDING)], unique=True, sparse=True)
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