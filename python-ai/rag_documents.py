DOCUMENTS: list[str] = [  # in-memory corpus used to build the FAISS index on startup
    "RAG stands for Retrieval-Augmented Generation: retrieve relevant context, then generate an answer using that context.",
    "Ollama exposes embeddings at POST /api/embeddings. You send { model, prompt } and receive { embedding: number[] }.",
    "Cosine similarity is a common way to rank how close two embedding vectors are for semantic search.",
    "Chunking splits long documents into smaller pieces so the retriever can find the most relevant parts.",
    "A good chunk size is a trade-off: too small loses context, too big hurts retrieval precision.",
    "For a first RAG prototype, start with a few in-memory documents before adding a database or vector store.",
    "Embeddings are numeric vectors that represent meaning; similar meanings tend to be close in vector space.",
    "A simple retrieval loop is: embed(query), embed(docs), score with cosine, then take top-k docs as context.",
    "Always keep the original text alongside its vector so you can inject the retrieved text back into the prompt.",
    "Use a consistent base URL for Ollama inside Docker, e.g. http://ollama:11434.",
]
