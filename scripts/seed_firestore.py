from operator import mod
from google import genai
from google.genai import types
from google.cloud import firestore
from google.cloud.firestore_v1.vector import Vector
import pathlib 
import os
PROJECT_ID = os.environ.get("GOOGLE_CLOUD_PROJECT", "helpdesk-agent-demo-8492")

LOCATION = os.environ.get("GOOGLE_CLOUD_LOCATION", "us-central1")
COLLECTION = "guides"
DOCS_DIR = pathlib.Path(__file__).resolve().parent.parent / "data" / "kb_docs"

client = genai.Client(vertexai=True, project=PROJECT_ID, location= LOCATION)

DATABASE = os.environ.get("FIRESTORE_DATABASE", "hepdeskdemo")
db = firestore.Client(project=PROJECT_ID, database=DATABASE)

md_files  =  sorted(DOCS_DIR.glob("*.md"))
print(f"Project: {PROJECT_ID} | Location: {LOCATION} | Database: {DATABASE} | Collection: {COLLECTION}")
print(f"Found {len(md_files)} markdown file(s) in {DOCS_DIR}\n")

total_chunks = 0

for file_idx, path in enumerate(md_files, start=1):
    text = path.read_text(encoding="utf-8")
    raw_chunks = text.split("\n## ")
    file_chunks = 0
    print(f"[{file_idx}/{len(md_files)}] Processing {path.name} ({len(raw_chunks)} raw chunks)...")

    for i, chunk in enumerate(raw_chunks):
        chunk = chunk.strip()
        if not chunk:
            print(f"  - Skipping empty chunk {i}")
            continue
        if i > 0:
            chunk = f"## {chunk}"

        preview = chunk.splitlines()[0][:60]
        print(f"  - [{i + 1}/{len(raw_chunks)}] Embedding {len(chunk)} chars: {preview!r}...")
        emb = client.models.embed_content(
            model="gemini-embedding-001",
            contents=chunk,
            config=types.EmbedContentConfig(
                output_dimensionality=768,
                task_type="RETRIEVAL_DOCUMENT",
            ),
        ).embeddings[0].values
        doc_id = f"{path.stem}-{i}"
        print(f"    -> Embedded ({len(emb)} dims). Saving to Firestore as '{doc_id}'...")

        db.collection(COLLECTION).document(doc_id).set(
            {
                "source": path.name,
                "text": chunk,
                "embedding": Vector(emb),
            }
        )
        file_chunks += 1
        total_chunks += 1

    print(f"  Seeded {path.name} ({file_chunks} chunks uploaded)\n")

print(f"Done. Uploaded {total_chunks} chunks from {len(md_files)} files.")

