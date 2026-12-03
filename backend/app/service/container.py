from ..rag.indexers import ElasticsearchIndexSink, VectorIndexSink
from ..rag.profile import IndexProfileRegistry
from ..rag.retrievers import ElasticsearchRetriever, HybridRetriever, MilvusRetriever
from .model_client import default_embedding_model
from .indexing_service import IndexingService
from .retrieval_service import RetrievalService
from .vector_store import MilvusVectorStore


index_profiles = IndexProfileRegistry()
embedding_model = default_embedding_model()
vector_store = MilvusVectorStore()

keyword_retriever = ElasticsearchRetriever()
vector_retriever = MilvusRetriever(embedding_model, vector_store, use_runtime_settings=True)
hybrid_retriever = HybridRetriever(keyword_retriever, vector_retriever)
retrieval_service = RetrievalService(hybrid_retriever, index_profiles)

indexing_service = IndexingService(
    index_profiles,
    sinks=[
        ElasticsearchIndexSink(),
        VectorIndexSink(embedding_model, vector_store, use_runtime_settings=True),
    ],
)
