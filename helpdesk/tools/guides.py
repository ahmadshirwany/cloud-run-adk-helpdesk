import os
from google import genai
from google.genai import types
from google.cloud import firestore
from google.cloud.firestore_v1.vector import Vector
from google.cloud.firestore_v1.base_vector_query import DistanceMeasure

PROJECT_ID = os.environ.get("GOOGLE_CLOUD_PROJECT", "helpdesk-agent-demo-8492")
LOCATION = os.environ.get("EMBEDDING_LOCATION", "us-central1")
DATABASE = os.environ.get("FIRESTORE_DATABASE", "hepdeskdemo")
COLLECTION = "guides"

client = genai.Client(vertexai=True, project=PROJECT_ID, location=LOCATION)
db = firestore.Client(project=PROJECT_ID, database=DATABASE)


def search_guides(question: str) -> list[dict]:
    """Search the company IT guides. Returns the 3 most relevant passages with their source file."""
    q = client.models.embed_content(
        model="gemini-embedding-001",
        contents=question,
        config=types.EmbedContentConfig(
            output_dimensionality=768,
            task_type="RETRIEVAL_QUERY",
        ),
    ).embeddings[0].values

    docs = (
        db.collection(COLLECTION)
        .find_nearest(
            vector_field="embedding",
            query_vector=Vector(q),
            distance_measure=DistanceMeasure.COSINE,
            limit=3,
            distance_result_field="distance",
        )
        .get()
    )

    return [
        {
            "source": d.get("source"),
            "text": d.get("text"),
            "distance": d.get("distance"),
        }
        for d in docs
    ]