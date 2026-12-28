from functools import lru_cache

from langgraph.graph import END, START, StateGraph

from app.graph import edges, nodes
from app.graph.checkpointer import get_checkpointer
from app.graph.state import BlogState

# Order shown in the progress UI. Loop-only nodes are left out.
STEPS = [
    "topic_discovery",
    "research",
    "research_validation",
    "blog_writing",
    "seo_optimization",
    "fact_checking",
    "quality_check",
    "reader_questions",
    "human_approval",
    "platform_selection",
    "platform_adaptation",
    "backlink_strategy",
    "image_prompt_generation",
    "final_review",
    "package_generation",
]


def build() -> StateGraph:
    graph = StateGraph(BlogState)
    for name in [*STEPS, "fact_correction", "quality_fix", "selective_regeneration"]:
        graph.add_node(name, getattr(nodes, name))

    graph.add_edge(START, "topic_discovery")
    graph.add_edge("topic_discovery", "research")
    graph.add_conditional_edges("research", edges.after_research, ["blog_writing", "research_validation"])
    graph.add_conditional_edges("research_validation", edges.after_validation, ["blog_writing", "research"])
    graph.add_edge("blog_writing", "seo_optimization")
    graph.add_conditional_edges("seo_optimization", edges.after_seo, ["seo_optimization", "fact_checking"])
    graph.add_conditional_edges("fact_checking", edges.after_fact_check, ["fact_correction", "quality_check"])
    graph.add_edge("fact_correction", "fact_checking")
    graph.add_conditional_edges("quality_check", edges.after_quality_check, ["quality_fix", "reader_questions"])
    graph.add_edge("quality_fix", "quality_check")
    graph.add_edge("reader_questions", "human_approval")
    graph.add_conditional_edges(
        "human_approval", edges.after_approval, ["platform_selection", "selective_regeneration", END]
    )
    graph.add_edge("selective_regeneration", "fact_checking")
    graph.add_edge("platform_selection", "platform_adaptation")
    graph.add_edge("platform_adaptation", "backlink_strategy")
    graph.add_edge("backlink_strategy", "image_prompt_generation")
    graph.add_edge("image_prompt_generation", "final_review")
    graph.add_conditional_edges(
        "final_review", edges.after_final_review, ["package_generation", "platform_adaptation", END]
    )
    graph.add_edge("package_generation", END)
    return graph


@lru_cache(maxsize=1)
def _compiled(checkpointer):
    return build().compile(checkpointer=checkpointer)


def get_graph():
    """Cached per checkpointer, so a reopened connection pool gets a fresh graph."""
    return _compiled(get_checkpointer())
